import assert from "node:assert/strict";
import { normText } from "../cdp-harness.mjs";
import {
  assertAuthenticatedHeaderProfile,
  assertEnterpriseContactPreselected,
  clickThemeToggle,
  extractJsonCodeBlocks,
  fillStep2Otp,
  getMainText,
  openMobileDrawer,
  readR1Doc,
  signInViaDemo,
  signInWithCredentials,
  withCleanPage,
} from "./helpers.mjs";

export function getTier3Tests() {
  return [
    {
      id: "T3-01",
      feature: "F2xF3",
      name: "Mobile drawer + theme toggle (Dark -> Light) persists across /pricing navigation",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          await page.goto("/");
          if ((await page.getThemeSnapshot()).attr !== "dark") {
            await clickThemeToggle(page);
          }
          await openMobileDrawer(page);
          await clickThemeToggle(page);
          assert.equal((await page.getThemeSnapshot()).attr, "light");
          await page.click(page.byLinkHref("/pricing"));
          assert.equal((await page.getLocation()).pathname, "/pricing");
          assert.equal((await page.getThemeSnapshot()).attr, "light");
          await page.assertNoHorizontalOverflow("T3-01 mobile light /pricing");
        });
      },
    },
    {
      id: "T3-02",
      feature: "F2xF15",
      name: "Light theme selected on / carries consistently into /app Core Bridge",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          if ((await page.getThemeSnapshot()).attr !== "light") {
            await clickThemeToggle(page);
          }
          await page.goto("/app");
          const snap = await page.getThemeSnapshot();
          assert.equal(snap.attr, "light");
          assert.ok(snap.bodyBgSum > 600, `Expected light background on /app, got ${snap.bodyBg}`);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T3-03",
      feature: "F7xF11",
      name: "Pricing Annual + Pro -> /register?plan=pro -> /profile Tab 4 shows Pro plan",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const annualBtn = page.byRole("button", /hang nam|annual|-20%/i, { within: "main" });
          if ((await page.queryAll(annualBtn)).length > 0) await page.click(annualBtn);
          await page.click(page.byLinkHref(/\/register\?plan=pro/i, { within: "main" }));
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Lê Pro");
          await page.fill(page.byInput({ type: "email", within: "main" }), "pro@startup.vn");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "Startup VN");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "ProPlan@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "ProPlan@2026");
          await page.click(page.byRole("checkbox", /.*/, { within: "main" }), { allowDomClick: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          await page.goto("/profile");
          await page.click(page.byRole("tab", /goi|billing|dich vu/i, { within: "main" }));
          assert.match(normText(await getMainText(page)), /\bpro\b/);
        });
      },
    },
    {
      id: "T3-04",
      feature: "F7xF9",
      name: "Pricing Enterprise BYOK -> /contact?plan=enterprise pre-fills and submits",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          await page.click(page.byLinkHref(/\/contact\?plan=enterprise/i, { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/contact");
          await assertEnterpriseContactPreselected(page);
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Phạm Enterprise");
          await page.fill(page.byInput({ type: "email", within: "main" }), "ent@bank.vn");
          await page.fill(page.byInput({ label: /cong ty|to chuc|company/i, within: "main" }), "Bank VN");
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          assert.match(normText(await getMainText(page)), /da nhan|thanh cong|cam on/);
        });
      },
    },
    {
      id: "T3-05",
      feature: "F10xF13",
      name: "Unauthenticated /profile -> /login?returnTo=/profile -> Demo Admin lands on /profile",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/profile");
          assert.equal((await page.getLocation()).pathname, "/login");
          await page.click(page.byRole("button", /admin|quan tri/i, { within: "main" }));
          await page.waitFor(
            async () => (await page.getLocation()).pathname === "/profile",
            { timeoutMs: 4000, description: "redirect back to /profile after login" },
          );
          assert.match(normText(await getMainText(page)), /admin@acme\.vn/);
        });
      },
    },
    {
      id: "T3-06",
      feature: "F12xF10",
      name: "Reset dev@acme.vn password -> old password fails -> new password logs in",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const otp = (await getMainText(page)).match(/\b(\d{6})\b/)?.[1] ?? "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "ResetOk@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "ResetOk@2026");
          await page.click(page.byRole("button", /dat lai|cap nhat|luu|xac nhan/i, { within: "main" }));

          await signInWithCredentials(page, "dev@acme.vn", "Demo@1234");
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);

          await signInWithCredentials(page, "dev@acme.vn", "ResetOk@2026");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "login with new reset password" },
          );
        });
      },
    },
    {
      id: "T3-07",
      feature: "F11xF13xF10",
      name: "Register newqa@viet.vn -> Sign Out in /profile -> Sign In again with newqa@viet.vn",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "QA Viet");
          await page.fill(page.byInput({ type: "email", within: "main" }), "newqa@viet.vn");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "Viet QA");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "VietQA@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "VietQA@2026");
          await page.click(page.byRole("checkbox", /.*/, { within: "main" }), { allowDomClick: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          await page.goto("/profile");
          await page.click(page.byRole("button", /dang xuat/i));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
          await signInWithCredentials(page, "newqa@viet.vn", "VietQA@2026");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "session populated for newqa@viet.vn" },
          );
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.email, "newqa@viet.vn");
        });
      },
    },
    {
      id: "T3-08",
      feature: "F13xF8",
      name: "Create MCP token in /profile -> navigate to /docs MCP Generator with session preserved",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /api|mcp|token/i, { within: "main" }));
          await page.fill(page.byInput({ label: /ten token|nhan|name/i, within: "main" }), "Docs Pair Token");
          await page.click(page.byRole("button", /tao token|tao moi/i, { within: "main" }));
          await page.goto("/docs");
          const jsonBlocks = await extractJsonCodeBlocks(page);
          assert.ok(jsonBlocks.length > 0);
          assert.ok(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T3-09",
      feature: "F8xF4",
      name: "Docs search + chapter navigation + browser Back/Forward history tracking",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const searchInput = (await page.queryAll(page.byInput({ type: "search", within: "main" }))).length > 0
            ? page.byInput({ type: "search", within: "main" })
            : page.byInput({ placeholder: /tim|search|loc/i, within: "main" });
          await page.fill(searchInput, "KMS");
          const firstResult = page.byLinkHref(/\/docs\/[a-z0-9-]+/i, { within: "main", index: 0 });
          const results = await page.queryAll(firstResult);
          assert.ok(results.length >= 1, "Docs search for 'KMS' must return at least 1 matching /docs/<slug> link in <main>");
          await page.click(firstResult);
          const secondLoc = (await page.getLocation()).pathname;
          assert.notEqual(secondLoc, "/docs", "Clicking matching Docs search result must navigate to /docs/<slug>");
          await page.goBack();
          assert.equal((await page.getLocation()).pathname, "/docs");
          await page.goForward();
          assert.equal((await page.getLocation()).pathname, secondLoc);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T3-10",
      feature: "F14xF9",
      name: "/500 -> /changelog status link -> filter Security releases",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/500");
          await page.click(page.byLinkHref("/changelog", { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/changelog");
          const beforeMain = await getMainText(page);
          await page.click(page.byRole("button", /security|bao mat/i, { within: "main" }));
          const afterMain = await getMainText(page);
          assert.notEqual(afterMain, beforeMain, "Filtering changelog by Security must update <main> items");
          assert.match(normText(afterMain), /kms|byok|bao mat|security/);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T3-11",
      feature: "F14xF10",
      name: "Visit /403 as developer -> switch account via /login -> sign in as admin@acme.vn",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "developer");
          await page.goto("/403");
          await page.click(page.byLinkHref("/login", { within: "main" }));
          await page.click(page.byRole("button", /admin|quan tri/i, { within: "main" }));
          await page.waitFor(
            async () => {
              const raw = await page.evaluate(() => localStorage.getItem("ce.auth.session"));
              return raw ? JSON.parse(raw).role === "admin" : false;
            },
            { timeoutMs: 4000, description: "admin session persisted after account switch" },
          );
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.role, "admin");
        });
      },
    },
    {
      id: "T3-12",
      feature: "F4xF15xF10",
      name: "Signed-in user opens legacy /#/repo/acme-api?node=api/main.py::app&view=impact with session preserved",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/#/repo/acme-api?node=api/main.py::app&view=impact");
          const loc = await page.getLocation();
          assert.ok(loc.hash.includes("repo/acme-api") || loc.pathname === "/app");
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.email, "admin@acme.vn");
          assert.deepEqual(page.pageErrors, []);
        });
      },
    },
    {
      id: "T3-13",
      feature: "F6xF8xF15",
      name: "Home Call Graph preview -> /docs -> /app funnel with zero overflow or errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          await page.click(page.byRole("button", /handle_|resolve_|parse_|analyze_|verify_|record_|webhook|\.py|::|mcp:tool:/i, { within: "main", index: 1 }));
          await page.click(page.byLinkHref("/docs", { within: "header" }));
          await page.assertNoHorizontalOverflow("T3-13 /docs");
          await page.goto("/app");
          await page.assertNoHorizontalOverflow("T3-13 /app");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T3-14",
      feature: "F13xF10",
      name: "Change password in /profile Tab 2 -> Sign Out -> Login requires updated password",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "developer");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /bao mat|mfa/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "Demo@1234");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "DevNew@2026");
          const confirm = await page.findInput({ type: "password", within: "main", index: 2 });
          if (confirm.found) {
            await page.fill(page.byInput({ type: "password", within: "main", index: 2 }), "DevNew@2026");
          }
          await page.click(page.byRole("button", /doi mat khau|cap nhat mat khau/i, { within: "main" }));
          await page.click(page.byRole("button", /dang xuat/i));

          await signInWithCredentials(page, "dev@acme.vn", "Demo@1234");
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);

          await signInWithCredentials(page, "dev@acme.vn", "DevNew@2026");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "login with changed password" },
          );
        });
      },
    },
    {
      id: "T3-15",
      feature: "F3xF13",
      name: "Header reflects authenticated state (/profile + Explorer) and reverts to guest CTAs on Sign Out",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          assert.equal((await page.findLinkByHref("/login", { within: "header" })).found, true);
          await signInViaDemo(page, "admin");
          await page.goto("/");
          await assertAuthenticatedHeaderProfile(page);
          await page.goto("/profile");
          await page.click(page.byRole("button", /dang xuat/i));
          assert.equal((await page.findLinkByHref("/login", { within: "header" })).found, true);
        });
      },
    },
    {
      id: "T3-16",
      feature: "F1xF4",
      name: "Every canonical route extracted from R1 plan resolves in Chrome without unexpected 404 or errors",
      async run(ctx) {
        const { content } = readR1Doc(ctx);
        const expected = [
          "/",
          "/login",
          "/register",
          "/forgot-password",
          "/profile",
          "/pricing",
          "/docs",
          "/security",
          "/changelog",
          "/contact",
          "/legal",
          "/app",
          "/403",
          "/404",
          "/500",
        ];
        const extracted = expected.filter((r) => content.includes(r));
        assert.equal(extracted.length, expected.length, "R1 doc must list all canonical routes");

        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          for (const r of extracted) {
            await page.goto(r);
            page.assertCleanNonCore();
            if (r !== "/404") {
              assert.doesNotMatch(normText(await page.getBodyText()), /khong tim thay trang.*404/);
            }
          }
        });
      },
    },
  ];
}
