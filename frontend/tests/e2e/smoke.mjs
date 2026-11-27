import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import {
  canConnectLoopback,
  launchBrowser,
  normText,
  parseCssRgbSum,
} from "./cdp-harness.mjs";

const SMOKE_HTML = `<!doctype html>
<html lang="vi" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Smoke Probe — Codebase Explorer</title>
  <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>" />
  <style>
    :root { --bg: #111318; --fg: #f3f4f7; }
    html[data-theme="light"] { --bg: #f3f4f7; --fg: #111318; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, sans-serif; background: var(--bg); color: var(--fg); }
    header { position: sticky; top: 0; z-index: 10; display: flex; gap: 12px; padding: 12px 16px; background: #1a1d24; color: #fff; }
    main { padding: 16px; max-width: 960px; margin: 0 auto; }
    .row { display: flex; gap: 12px; flex-wrap: wrap; margin-top: 12px; }
    input, button { padding: 8px 12px; font-size: 14px; }
    .occluded-wrap { position: relative; margin-top: 16px; width: 200px; height: 40px; }
    .occluded-btn { width: 200px; height: 40px; }
    .blocker { position: absolute; inset: 0; background: rgba(255,0,0,0.2); z-index: 2; }
  </style>
</head>
<body>
  <header>
    <a href="/">Codebase Explorer</a>
    <nav aria-label="Điều hướng chính">
      <a href="/pricing">Bảng giá</a>
      <a href="/login">Đăng nhập</a>
    </nav>
    <button type="button" id="theme-btn" aria-label="Chuyển giao diện sáng tối">Đổi giao diện</button>
  </header>
  <main>
    <h1 id="page-heading">Trang kiểm thử khói</h1>
    <p id="route-label"></p>
    <form id="probe-form" class="row">
      <label for="email-input">Email công việc</label>
      <input id="email-input" type="email" placeholder="ten@congty.vn" />
      <button type="submit">Gửi kiểm tra</button>
    </form>
    <p id="status-msg" role="status"></p>
    <div class="occluded-wrap">
      <button type="button" class="occluded-btn">Nút bị che</button>
      <div class="blocker" aria-hidden="true"></div>
    </div>
  </main>
  <script>
    const routeLabel = document.getElementById("route-label");
    const heading = document.getElementById("page-heading");
    const emailInput = document.getElementById("email-input");
    const statusMsg = document.getElementById("status-msg");
    const form = document.getElementById("probe-form");

    // Giả lập React 18 _valueTracker trên controlled input
    let trackedValue = "";
    emailInput._valueTracker = {
      getValue: () => trackedValue,
      setValue: (v) => { trackedValue = String(v); },
    };

    let reactChangeCount = 0;
    emailInput.addEventListener("input", () => {
      if (emailInput._valueTracker.getValue() !== emailInput.value) {
        reactChangeCount += 1;
        emailInput._valueTracker.setValue(emailInput.value);
      }
    });

    function syncRoute() {
      routeLabel.textContent = "route:" + location.pathname;
      if (location.pathname === "/pricing") {
        heading.textContent = "Bảng giá dịch vụ";
      } else {
        heading.textContent = "Trang kiểm thử khói";
      }
    }

    document.querySelectorAll("a[href]").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        history.pushState({}, "", a.getAttribute("href"));
        syncRoute();
      });
    });

    document.getElementById("theme-btn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
    });

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      statusMsg.textContent = "ok:" + emailInput.value + ":changes=" + reactChangeCount;
    });

    window.__triggerErrors = () => {
      console.error("smoke_console_error");
      setTimeout(() => { throw new Error("smoke_uncaught_error"); }, 10);
    };

    syncRoute();
  </script>
</body>
</html>`;

async function main() {
  const beforeTmp = new Set(
    fs.readdirSync(os.tmpdir()).filter((n) => n.startsWith("ce-chrome-")),
  );

  const loopbackOk = await canConnectLoopback();
  let server = null;
  let baseUrl = "http://127.0.0.1:4173";
  let virtualFiles = null;

  if (loopbackOk) {
    server = http.createServer((req, res) => {
      const reqPath = new URL(req.url || "/", "http://127.0.0.1").pathname;
      if (reqPath.startsWith("/api/")) {
        res.writeHead(500, { "content-type": "application/json" });
        res.end(JSON.stringify({ detail: "offline" }));
        return;
      }
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(SMOKE_HTML);
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const addr = server.address();
    baseUrl = `http://127.0.0.1:${addr.port}`;
  } else {
    virtualFiles = new Map([
      ["/", { status: 200, contentType: "text/html; charset=utf-8", body: SMOKE_HTML }],
      ["/index.html", { status: 200, contentType: "text/html; charset=utf-8", body: SMOKE_HTML }],
    ]);
  }

  let browser = null;
  try {
    assert.equal(normText("Đăng nhập ngay"), "dang nhap ngay");

    browser = await launchBrowser({ transport: "pipe" });
    const page = await browser.newPage({ baseUrl, virtualFiles });

    // 1. Desktop navigation + clean errors
    await page.setViewport("desktop");
    await page.goto("/");
    page.assertCleanNonCore();

    const heading = await page.findByRole("heading", /kiem thu khoi/i);
    assert.equal(heading.found, true);

    // 2. React-style _valueTracker fill + submit
    const emailInput = page.byInput({ type: "email", label: /email cong viec/i });
    await page.assertElementVisibleAndUnoccluded(emailInput, "email input desktop");
    await page.fill(emailInput, "dev@acme.vn");
    await page.click(page.byRole("button", /gui kiem tra/i));

    const status = await page.findByRole("status", /ok:dev@acme\.vn/i);
    assert.equal(status.found, true, `Expected status with ok:dev@acme.vn, got ${status.first?.text}`);
    assert.match(status.first.text, /changes=1/);

    // 3. CDP insertText input
    await page.fill(emailInput, "cdp@acme.vn", { method: "cdp" });
    await page.click(page.byRole("button", /gui kiem tra/i));
    const statusCdp = await page.findByRole("status", /ok:cdp@acme\.vn/i);
    assert.equal(statusCdp.found, true);

    // 4. SPA link navigation + theme flip
    await page.click(page.byLinkHref("/pricing"));
    const loc = await page.getLocation();
    assert.equal(loc.pathname, "/pricing");
    const pricingHeading = await page.findByRole("heading", /bang gia dich vu/i);
    assert.equal(pricingHeading.found, true);

    const darkSnap = await page.getThemeSnapshot();
    assert.equal(darkSnap.attr, "dark");
    assert.ok(parseCssRgbSum(darkSnap.bodyBg) < 120);

    await page.click(page.byRole("button", /giao dien/i));
    const lightSnap = await page.getThemeSnapshot();
    assert.equal(lightSnap.attr, "light");
    assert.ok(parseCssRgbSum(lightSnap.bodyBg) > 600);

    // 5. Desktop & Mobile overflow + occlusion detection
    await page.assertNoHorizontalOverflow("smoke desktop");
    await page.setViewport("mobile");
    await page.assertNoHorizontalOverflow("smoke mobile");

    // 5b. Negative test: 400px-wide element under VIEWPORT_MOBILE (375x812) MUST throw
    await page.evaluate(() => {
      const box = document.createElement("div");
      box.id = "smoke-overflow-400";
      box.style.width = "400px";
      box.style.height = "20px";
      box.textContent = "overflow-probe";
      document.body.appendChild(box);
    });
    let caughtMobileOverflow = false;
    try {
      await page.assertNoHorizontalOverflow("smoke mobile 400px negative");
    } catch (err) {
      caughtMobileOverflow = /horizontal overflow/i.test(err.message);
    } finally {
      await page.evaluate(() => {
        document.getElementById("smoke-overflow-400")?.remove();
      });
    }
    assert.equal(
      caughtMobileOverflow,
      true,
      "assertNoHorizontalOverflow must THROW on 400px element at VIEWPORT_MOBILE (375x812)",
    );
    await page.assertNoHorizontalOverflow("smoke mobile restored");

    await page.assertElementVisibleAndUnoccluded(
      page.byRole("button", /gui kiem tra/i),
      "submit button mobile",
    );

    // 6. Verify occluded element is caught loudly
    let caughtOcclusion = false;
    try {
      await page.assertElementVisibleAndUnoccluded(
        page.byRole("button", /nut bi che/i),
        "occluded probe button",
      );
    } catch (err) {
      caughtOcclusion = /occluded/i.test(err.message);
    }
    assert.equal(caughtOcclusion, true, "assertElementVisibleAndUnoccluded must reject occluded element");

    // 7. Verify console.error, pageerror, and /api/me trapping
    await page.evaluate(() => window.__triggerErrors());
    await page.waitFor(
      () => page.consoleErrors.length >= 1 && page.pageErrors.length >= 1,
      { timeoutMs: 2000, description: "console & page errors" },
    );
    assert.ok(page.consoleErrors.some((e) => e.text.includes("smoke_console_error")));
    assert.ok(page.pageErrors.some((e) => e.text.includes("smoke_uncaught_error")));

    await page.evaluate(() => {
      fetch("/api/me").catch(() => {});
    });
    await page.waitFor(() => page.apiMeRequests.length >= 1, {
      timeoutMs: 2000,
      description: "/api/me request capture",
    });

    // 8. Verify waitForReady throws explicitly on blank #root
    await page.evaluate(() => {
      document.body.innerHTML = '<div id="root"></div>';
    });
    let caughtBlankRoot = false;
    try {
      await page.waitForReady(300);
    } catch (err) {
      caughtBlankRoot = /#root|empty|timeout/i.test(err.message);
    }
    assert.equal(caughtBlankRoot, true, "waitForReady must throw explicitly on blank #root");

    await page.close();
    console.log(
      `[smoke] PASS (mode=${loopbackOk ? "http" : "cdp-fetch-interceptor"}, desktop+mobile+react-input+occlusion+errors verified)`,
    );
  } finally {
    if (browser) await browser.close();
    if (server) await new Promise((resolve) => server.close(() => resolve()));
  }

  const afterTmp = fs
    .readdirSync(os.tmpdir())
    .filter((n) => n.startsWith("ce-chrome-") && !beforeTmp.has(n));
  assert.deepEqual(afterTmp, [], `Leaked Chrome temp dirs: ${afterTmp.join(", ")}`);
}

main().catch((err) => {
  console.error("[smoke] FAIL:", err);
  process.exit(1);
});
