import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { canConnectLoopback, delay, launchBrowser } from "./cdp-harness.mjs";
import { getTier1Tests } from "./tiers/tier1-features.mjs";
import { getTier2Tests } from "./tiers/tier2-boundaries.mjs";
import { getTier3Tests } from "./tiers/tier3-combinations.mjs";
import { getTier4Tests } from "./tiers/tier4-scenarios.mjs";

function parseArgs(argv) {
  const opts = {
    tier: "all",
    url: null,
    noPreview: false,
    verbose: false,
    transport: "pipe",
    filter: null,
    allowEmpty: false,
  };
  for (const arg of argv) {
    if (arg.startsWith("--tier=")) opts.tier = arg.slice("--tier=".length);
    else if (arg.startsWith("--url=")) opts.url = arg.slice("--url=".length);
    else if (arg === "--no-preview") opts.noPreview = true;
    else if (arg === "--verbose" || arg === "-v") opts.verbose = true;
    else if (arg === "--allow-empty") opts.allowEmpty = true;
    else if (arg.startsWith("--transport=")) opts.transport = arg.slice("--transport=".length);
    else if (arg.startsWith("--filter=")) opts.filter = new RegExp(arg.slice("--filter=".length), "i");
  }
  return opts;
}

function stripAnsi(s) {
  return String(s ?? "").replace(/\x1b\[[0-9;]*m/g, "");
}

async function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const addr = srv.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

async function waitForHttpOk(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await delay(120);
  }
  throw new Error(`Timed out waiting for Vite preview server at ${url}`);
}

function killProcessTree(proc) {
  if (!proc) return;
  try {
    proc.stdout?.destroy();
    proc.stderr?.destroy();
  } catch {
    // ignore
  }
  if (proc.pid) {
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], {
        windowsHide: true,
        stdio: "ignore",
      });
    } else {
      try {
        proc.kill("SIGKILL");
      } catch {
        // ignore
      }
    }
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const e2eDir = import.meta.dirname;
  const frontendDir = path.resolve(e2eDir, "../..");
  const repoRoot = path.resolve(frontendDir, "..");
  const distDir = path.join(frontendDir, "dist");
  const distIndex = path.join(distDir, "index.html");

  const tierEntries = [
    { key: "1", label: "Tier 1 (Features)", tests: getTier1Tests() },
    { key: "2", label: "Tier 2 (Boundaries & Geometry)", tests: getTier2Tests() },
    { key: "3", label: "Tier 3 (Pairwise Combinations)", tests: getTier3Tests() },
    { key: "4", label: "Tier 4 (Real-World Scenarios)", tests: getTier4Tests() },
  ];

  const validTierKeys = new Set(["1", "2", "3", "4"]);
  let selectedKeys;
  if (opts.tier === "all") {
    selectedKeys = new Set(["1", "2", "3", "4"]);
  } else {
    const tokens = opts.tier
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (tokens.length === 0) {
      throw new Error(`Invalid --tier=${opts.tier}. Use 1, 2, 3, 4, or all.`);
    }
    for (const tok of tokens) {
      if (!validTierKeys.has(tok)) {
        throw new Error(`Invalid --tier=${opts.tier} (unknown tier "${tok}"). Use 1, 2, 3, 4, or all.`);
      }
    }
    selectedKeys = new Set(tokens);
  }

  const selectedTiers = tierEntries
    .filter((t) => selectedKeys.has(t.key))
    .map((tier) => ({
      ...tier,
      tests: opts.filter
        ? tier.tests.filter((t) => opts.filter.test(`${t.id} ${t.name}`))
        : tier.tests,
    }));

  const matchedCount = selectedTiers.reduce((sum, t) => sum + t.tests.length, 0);
  if (matchedCount === 0 && !opts.allowEmpty) {
    throw new Error(
      `No E2E tests matched (--tier=${opts.tier}${opts.filter ? `, --filter=${opts.filter}` : ""}). Pass --allow-empty to permit 0 matched tests.`,
    );
  }
  if (matchedCount === 0 && opts.allowEmpty) {
    console.log("[e2e] 0 tests matched (--allow-empty specified); exiting 0.");
    process.exit(0);
  }

  let baseUrl = opts.url;
  let interceptDistDir = null;
  let viteProc = null;

  if (!baseUrl) {
    if (!fs.existsSync(distIndex)) {
      throw new Error(
        `Built frontend bundle missing at ${distIndex}. Run "npm.cmd --prefix frontend run build" first.`,
      );
    }

    const loopbackOk = await canConnectLoopback();
    if (loopbackOk && !opts.noPreview) {
      const port = await getFreePort();
      const viteBin = path.join(frontendDir, "node_modules", "vite", "bin", "vite.js");
      viteProc = spawn(
        process.execPath,
        [viteBin, "preview", "--host", "127.0.0.1", "--port", String(port), "--strictPort"],
        {
          cwd: frontendDir,
          stdio: ["ignore", "pipe", "pipe"],
          windowsHide: true,
        },
      );
      if (opts.verbose) {
        viteProc.stdout.on("data", (d) => process.stdout.write(`[vite] ${stripAnsi(d)}`));
        viteProc.stderr.on("data", (d) => process.stderr.write(`[vite] ${stripAnsi(d)}`));
      }
      baseUrl = `http://127.0.0.1:${port}`;
      await waitForHttpOk(`${baseUrl}/`, 15000);
      console.log(`[e2e] Serving frontend/dist via vite preview at ${baseUrl}`);
    } else if (!loopbackOk) {
      console.log(
        "[e2e] Loopback TCP blocked by sandbox (EACCES); activating CDP Fetch.enable dist interceptor for frontend/dist",
      );
      baseUrl = "http://127.0.0.1:4173";
      interceptDistDir = distDir;
    } else {
      baseUrl = "http://127.0.0.1:4173";
    }
  } else {
    console.log(`[e2e] Attaching to external URL: ${baseUrl}`);
  }

  let browser = null;
  const summary = [];
  let totalPass = 0;
  let totalFail = 0;

  try {
    browser = await launchBrowser({ transport: opts.transport });

    const ctx = {
      browser,
      baseUrl,
      interceptDistDir,
      frontendDir,
      repoRoot,
      verbose: opts.verbose,
      async newPage() {
        return browser.newPage({ baseUrl, interceptDistDir });
      },
    };

    for (const tier of selectedTiers) {
      const tests = tier.tests;

      let tierPass = 0;
      let tierFail = 0;
      const failures = [];

      console.log(`\n=== ${tier.label} (${tests.length} tests) ===`);
      for (const tc of tests) {
        const started = Date.now();
        try {
          await tc.run(ctx);
          tierPass += 1;
          totalPass += 1;
          if (opts.verbose) {
            console.log(`  PASS ${tc.id} [${tc.feature}] ${tc.name} (${Date.now() - started}ms)`);
          }
        } catch (err) {
          tierFail += 1;
          totalFail += 1;
          const msg = err?.message || String(err);
          failures.push({ id: tc.id, name: tc.name, error: msg });
          console.error(`  FAIL ${tc.id} [${tc.feature}] ${tc.name}\n       ${msg}`);
        }
      }

      summary.push({ label: tier.label, pass: tierPass, fail: tierFail, total: tests.length, failures });
      console.log(`--- ${tier.label}: ${tierPass}/${tests.length} passed, ${tierFail} failed ---`);
    }

    console.log("\n================ E2E SUMMARY ================");
    for (const s of summary) {
      console.log(`${s.label}: ${s.pass}/${s.total} PASS (${s.fail} FAIL)`);
    }
    console.log(`TOTAL: ${totalPass}/${totalPass + totalFail} PASS, ${totalFail} FAIL`);
  } finally {
    if (browser) await browser.close();
    killProcessTree(viteProc);
  }

  const exitZero = totalFail === 0 && (totalPass + totalFail > 0 || opts.allowEmpty);
  process.exit(exitZero ? 0 : 1);
}

main().catch((err) => {
  console.error("[e2e] FATAL:", err);
  process.exit(1);
});
