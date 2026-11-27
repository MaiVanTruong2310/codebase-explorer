import assert from "node:assert/strict";
import { normText } from "../cdp-harness.mjs";
import {
  ALL_CORE_AND_NONCORE_ROUTES,
  clickNonCurrentSessionRevoke,
  clickThemeToggle,
  extractJsonCodeBlocks,
  fillStep2Otp,
  getMainText,
  openMobileDrawer,
  signInViaDemo,
  signInWithCredentials,
  withCleanPage,
} from "./helpers.mjs";

export function getTier4Tests() {
  return [
    {
      id: "T4-01",
      feature: "F2,F3,F4,F5,F6,F7,F11,F13,F15",
      name: "Developer Self-Serve Onboarding & MCP Token Setup",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          page.assertCleanNonCore();
          await page.click(page.byRole("button", /handle_|resolve_|parse_|analyze_|verify_|record_|webhook|\.py|::|mcp:tool:/i, { within: "main", index: 1 }));
          await page.click(page.byRole("tab", /.*/, { within: "main", index: 1 }));

          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          const annualBtn = page.byRole("button", /hang nam|annual|-20%/i, { within: "main" });
          if ((await page.queryAll(annualBtn)).length > 0) await page.click(annualBtn);
          await page.click(page.byLinkHref(/\/register\?plan=pro/i, { within: "main" }));

          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Minh Nguyễn");
          await page.fill(page.byInput({ type: "email", within: "main" }), "minh@techvn.io");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "TechVN");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "TechVN@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "TechVN@2026");
          await page.click(page.byRole("checkbox", /.*/, { within: "main" }), { allowDomClick: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));

          await page.goto("/profile");
          assert.match(normText(await getMainText(page)), /techvn/);
          await page.click(page.byRole("tab", /goi|billing|dich vu/i, { within: "main" }));
          assert.match(normText(await getMainText(page)), /\bpro\b/);

          await page.click(page.byRole("tab", /api|mcp|token/i, { within: "main" }));
          await page.fill(page.byInput({ label: /ten token|nhan|name/i, within: "main" }), "Cursor Local");
          await page.click(page.byRole("button", /tao token|tao moi/i, { within: "main" }));
          assert.match(await getMainText(page), /Cursor Local/);

          await page.goto("/app");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T4-02",
      feature: "F3,F4,F8,F9,F15",
      name: "Security Architect Audit & MCP Config Integration",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          await page.click(page.byLinkHref("/security", { within: "header" }));
          assert.match(normText(await getMainText(page)), /zero-code|kms|byok/);

          await page.click(page.byLinkHref("/docs", { within: "header" }));
          const searchInput = (await page.queryAll(page.byInput({ type: "search", within: "main" }))).length > 0
            ? page.byInput({ type: "search", within: "main" })
            : page.byInput({ placeholder: /tim|search|loc/i, within: "main" });
          await page.fill(searchInput, "MCP");

          const cursorBtn = page.byRole("button", /cursor/i, { within: "main" });
          if ((await page.queryAll(cursorBtn)).length > 0) await page.click(cursorBtn);
          const blocks = await extractJsonCodeBlocks(page);
          assert.ok(blocks.length > 0, "Expected valid MCP JSON config");

          await page.click(page.byRole("button", /sao chep|copy/i, { within: "main" }));
          assert.match(normText(await getMainText(page)), /da sao chep|copied/);

          await page.goto("/app");
          page.assertCleanNonCore();
          await page.click(page.byLinkHref(/^\/$/));
          assert.equal((await page.getLocation()).pathname, "/");
        });
      },
    },
    {
      id: "T4-03",
      feature: "F3,F5,F7,F9",
      name: "Enterprise Procurement & Legal Compliance",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const seats = page.byInput({ type: "number", within: "main" });
          await page.fill(seats, "1", { blur: true });
          assert.ok(Number((await page.queryAll(seats))[0].value) >= 2);
          await page.fill(seats, "10", { blur: true });

          await page.click(page.byLinkHref(/\/contact\?plan=enterprise/i, { within: "main" }));
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /vui long/);

          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Nguyễn Procurement");
          await page.fill(page.byInput({ type: "email", within: "main" }), "procure@enterprise.vn");
          await page.fill(page.byInput({ label: /cong ty|to chuc|company/i, within: "main" }), "Enterprise Group");
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /da nhan|thanh cong|cam on/);

          await page.goto("/legal");
          const tab2 = page.byRole("tab", /.*/, { within: "main", index: 1 });
          await page.click(tab2);
          assert.equal((await page.queryAll(tab2))[0].ariaSelected, "true");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T4-04",
      feature: "F4,F5,F10,F12,F13,F14",
      name: "Protected Route Guard, Password Recovery & Error Recovery",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/profile");
          assert.equal((await page.getLocation()).pathname, "/login");

          await page.click(page.byLinkHref("/forgot-password", { within: "main" }));
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const otp = (await getMainText(page)).match(/\b(\d{6})\b/)?.[1] ?? "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "Recov@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "Recov@2026");
          await page.click(page.byRole("button", /dat lai|cap nhat|luu|xac nhan/i, { within: "main" }));

          await signInWithCredentials(page, "dev@acme.vn", "Recov@2026");
          await page.goto("/profile");
          assert.match(normText(await getMainText(page)), /dev@acme\.vn/);

          await page.goto("/500");
          await page.click(page.byLinkHref("/changelog", { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/changelog");

          await page.goto("/403");
          assert.equal((await page.findByRole("heading", /403/i)).found, true);

          await page.goto("/unknown-url-e2e");
          assert.equal((await page.findByRole("heading", /404/i)).found, true);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T4-05",
      feature: "F2,F3,F6,F7,F8,F9,F10,F11,F13,F14,F15",
      name: "Mobile Developer Full-App Inspection (375x812)",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          await page.goto("/");
          await openMobileDrawer(page);
          await clickThemeToggle(page);
          await page.pressKey("Escape");

          for (const route of ["/", "/pricing", "/docs", "/security", "/login", "/register", "/app", "/404"]) {
            await page.goto(route);
            await page.assertNoHorizontalOverflow(`T4-05 mobile ${route}`);
            page.assertCleanNonCore();
          }

          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.assertNoHorizontalOverflow("T4-05 mobile /profile");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T4-06",
      feature: "F4,F5,F10,F13,F15",
      name: "Legacy Hash Deep-Link & Multi-Role Tenant Switch",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/#/repo/core-service?node=app/core.py::Engine.run&view=impact");
          assert.doesNotMatch(normText(await page.getBodyText()), /404|khong tim thay trang/);

          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          assert.match(normText(await page.getBodyText()), /admin@acme\.vn/);

          await page.click(page.byRole("button", /dang xuat/i));
          await signInViaDemo(page, "developer");
          await page.goto("/profile");
          assert.match(normText(await page.getBodyText()), /dev@acme\.vn/);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T4-07",
      feature: "F5,F10,F13",
      name: "User Profile Security Lifecycle (Profile Edit, 2FA, Session Revoke, Password Change)",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.fill(page.byInput({ label: /ho.*ten|ten hien thi|name/i, within: "main" }), "Nguyễn Quản Lifecycle");
          await page.click(page.byRole("button", /luu|cap nhat/i, { within: "main" }));

          await page.click(page.byRole("tab", /bao mat|mfa/i, { within: "main" }));
          const mfaBtn = page.byRole("button", /bat.*2fa|bat.*mfa|kich hoat|bat xac thuc/i, { within: "main" });
          if ((await page.queryAll(mfaBtn)).length > 0) {
            await page.click(mfaBtn);
          } else {
            await page.click(page.byRole("switch", /.*/, { within: "main" }), { allowDomClick: true });
          }
          assert.match(normText(await getMainText(page)), /khoi phuc|recovery/);

          await clickNonCurrentSessionRevoke(page);

          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "Demo@1234");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "Lifecycle@2026");
          const confirm = await page.findInput({ type: "password", within: "main", index: 2 });
          if (confirm.found) {
            await page.fill(page.byInput({ type: "password", within: "main", index: 2 }), "Lifecycle@2026");
          }
          await page.click(page.byRole("button", /doi mat khau|cap nhat mat khau/i, { within: "main" }));

          await page.click(page.byRole("button", /dang xuat/i));
          await signInWithCredentials(page, "admin@acme.vn", "Demo@1234");
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);

          await signInWithCredentials(page, "admin@acme.vn", "Lifecycle@2026");
          // Nếu MFA đang bật, hoàn tất bước OTP
          const otpField = await page.findInput({ label: /otp|ma xac thuc/i });
          if (otpField.found) {
            await page.fill(page.byInput({ label: /otp|ma xac thuc/i }), "123456");
            await page.click(page.byRole("button", /xac nhan|dang nhap/i, { within: "main" }));
          }
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "re-login with lifecycle updated password" },
          );
        });
      },
    },
    {
      id: "T4-08",
      feature: "F1-F15",
      name: "Full Desktop Navigation Crawl & Zero-Regression Audit (1440x900) in Dark & Light",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("desktop");
          await signInViaDemo(page, "admin");

          for (const theme of ["dark", "light"]) {
            await page.goto("/");
            if ((await page.getThemeSnapshot()).attr !== theme) {
              await clickThemeToggle(page);
            }
            for (const route of ALL_CORE_AND_NONCORE_ROUTES) {
              await page.goto(route);
              page.assertCleanNonCore();
              await page.assertNoHorizontalOverflow(`T4-08 ${theme} ${route}`);
              const heading = await page.findByRole("heading", /.+/);
              assert.ok(heading.found, `Route ${route} (${theme}) must render a heading`);
            }
          }
        });
      },
    },
  ];
}
