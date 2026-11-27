import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";

const args = new Set(process.argv.slice(2));
const strictMode = args.has("--strict");
const verboseMode = args.has("--verbose");

const unitDir = import.meta.dirname;
const frontendDir = path.resolve(unitDir, "../..");
const frontendNodeModules = path.join(frontendDir, "node_modules");

const requireFromFrontend = createRequire(path.join(frontendDir, "package.json"));
const esbuild = requireFromFrontend("esbuild");

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "ce-unit-"));

async function bundleIfPresent(relTsPath, outName) {
  const absTs = path.join(frontendDir, relTsPath);
  if (!fs.existsSync(absTs)) {
    return "";
  }
  const outFile = path.join(tmpDir, outName);
  await esbuild.build({
    entryPoints: [absTs],
    outfile: outFile,
    bundle: true,
    format: "esm",
    platform: "node",
    target: "node24",
    nodePaths: [frontendNodeModules],
    define: {
      "import.meta.env": JSON.stringify({ MODE: "test", DEV: false, PROD: false }),
    },
  });
  return outFile;
}

let exitCode = 1;
try {
  const explorerBundle = await bundleIfPresent("src/state/explorer.ts", "explorer.mjs");
  const validationBundle = await bundleIfPresent("src/features/auth/validation.ts", "validation.mjs");
  const authStoreBundle = await bundleIfPresent("src/features/auth/authStore.ts", "authStore.mjs");
  const clientBundle = await bundleIfPresent("src/api/client.ts", "client.mjs");
  const sandboxFixturesBundle = await bundleIfPresent(
    "src/pages/app-bridge/sandboxFixtures.ts",
    "sandboxFixtures.mjs",
  );

  const missingM1 = [];
  if (!validationBundle) missingM1.push("src/features/auth/validation.ts");
  if (!authStoreBundle) missingM1.push("src/features/auth/authStore.ts");

  if (strictMode && missingM1.length > 0) {
    console.error(`[unit] --strict: BLOCKED_WAITING_FOR_M1 (${missingM1.join(", ")})`);
  }

  const testFiles = [
    path.join(unitDir, "harness-self.test.mjs"),
    path.join(unitDir, "auth-contracts.test.mjs"),
    path.join(unitDir, "core-queries.test.mjs"),
  ];

  const nodeArgs = ["--test"];
  if (verboseMode) {
    nodeArgs.push("--test-reporter=spec");
  }
  nodeArgs.push(...testFiles);

  const result = spawnSync(process.execPath, nodeArgs, {
    cwd: frontendDir,
    stdio: "inherit",
    windowsHide: true,
    env: {
      ...process.env,
      CE_UNIT_FRONTEND_DIR: frontendDir,
      CE_UNIT_TMP_DIR: tmpDir,
      CE_UNIT_EXPLORER_BUNDLE: explorerBundle,
      CE_UNIT_VALIDATION_BUNDLE: validationBundle,
      CE_UNIT_AUTHSTORE_BUNDLE: authStoreBundle,
      CE_UNIT_CLIENT_BUNDLE: clientBundle,
      CE_UNIT_SANDBOX_FIXTURES_BUNDLE: sandboxFixturesBundle,
      CE_UNIT_STRICT: strictMode ? "1" : "0",
    },
  });

  exitCode = result.status ?? 1;
  const statusLabel =
    exitCode !== 0
      ? "FAIL"
      : missingM1.length > 0
      ? "PASS_WITH_PENDING_M1"
      : "PASS";
  console.log(`[unit] status=${statusLabel} missingM1=${missingM1.length} strict=${strictMode}`);
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

process.exit(exitCode);
