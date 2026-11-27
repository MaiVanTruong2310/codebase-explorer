import assert from "node:assert/strict";
import { normText, parseCssRgbSum } from "../cdp-harness.mjs";
import {
  assertAuthenticatedHeaderProfile,
  clickNonCurrentSessionRevoke,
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

export function getTier1Tests() {
  return [
    // =========================================================================
    // F1: R1 UI Design & Development Plan (docs/design/ui-non-core-plan.md)
    // =========================================================================
    {
      id: "T1-F01-01",
      feature: "F1",
      name: "R1 plan exists, non-empty (>= 8KB), and written in Vietnamese",
      async run(ctx) {
        const { content, norm } = readR1Doc(ctx);
        assert.ok(Buffer.byteLength(content, "utf8") >= 8192, "R1 doc must be >= 8KB");
        assert.match(norm, /giao dien|trang chu|dang nhap|luong core/);
      },
    },
    {
      id: "T1-F01-02",
      feature: "F1",
      name: "R1 plan analyzes both graphify and codebase-memory-mcp",
      async run(ctx) {
        const { norm } = readR1Doc(ctx);
        assert.match(norm, /graphify/);
        assert.match(norm, /codebase-memory-mcp/);
        assert.ok(
          norm.indexOf("graphify") !== -1 && norm.indexOf("codebase-memory-mcp") !== -1,
          "Must analyze both reference systems",
        );
      },
    },
    {
      id: "T1-F01-03",
      feature: "F1",
      name: "R1 plan sitemap covers all required non-core, supporting, error, and core bridge routes",
      async run(ctx) {
        const { content } = readR1Doc(ctx);
        const requiredRoutes = [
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
        for (const r of requiredRoutes) {
          assert.ok(content.includes(r), `R1 sitemap must document route ${r}`);
        }
      },
    },
    {
      id: "T1-F01-04",
      feature: "F1",
      name: "R1 plan documents visual design system tokens, typography, and breakpoints",
      async run(ctx) {
        const { content, norm } = readR1Doc(ctx);
        for (const token of ["--bg", "--surface", "--accent", "--kind-", "--conf-"]) {
          assert.ok(content.includes(token), `R1 doc must specify token ${token}`);
        }
        assert.match(norm, /dark|light|typography|font|breakpoint|900px|375px/);
      },
    },
    {
      id: "T1-F01-05",
      feature: "F1",
      name: "R1 plan specifies non-core <-> core transition flows and #/repo/<id> compatibility",
      async run(ctx) {
        const { content, norm } = readR1Doc(ctx);
        assert.ok(content.includes("/app"), "R1 doc must specify /app bridge");
        assert.match(content, /#\/repo\//);
        assert.match(norm, /topbar|core|chuyen tiep|handoff/);
      },
    },

    // =========================================================================
    // F2: Visual Design System & Dual-Theme Engine
    // =========================================================================
    {
      id: "T1-F02-01",
      feature: "F2",
      name: "Home loads with explicit data-theme (dark|light) and styled body background",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          page.assertCleanNonCore();
          const snap = await page.getThemeSnapshot();
          assert.ok(snap.attr === "dark" || snap.attr === "light", `Unexpected data-theme=${snap.attr}`);
          assert.ok(snap.bodyBgSum !== null, `Invalid bodyBg=${snap.bodyBg}`);
        });
      },
    },
    {
      id: "T1-F02-02",
      feature: "F2",
      name: "Clicking theme toggle flips data-theme and measurably updates background/text colors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const before = await page.getThemeSnapshot();
          await clickThemeToggle(page);
          const after = await page.getThemeSnapshot();
          assert.notEqual(after.attr, before.attr, "data-theme must change on toggle");
          assert.notEqual(after.bodyBg, before.bodyBg, "body background color must change");
          assert.notEqual(after.bodyColor, before.bodyColor, "body text color must change");
        });
      },
    },
    {
      id: "T1-F02-03",
      feature: "F2",
      name: "Light theme persists in localStorage ce.theme across page reload",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const initial = await page.getThemeSnapshot();
          if (initial.attr !== "light") {
            await clickThemeToggle(page);
          }
          assert.equal((await page.getThemeSnapshot()).attr, "light");
          const stored = await page.evaluate(() => localStorage.getItem("ce.theme"));
          assert.equal(stored, "light");
          await page.reload();
          const afterReload = await page.getThemeSnapshot();
          assert.equal(afterReload.attr, "light");
          assert.ok(afterReload.bodyBgSum > 600, `Expected light bg luminance > 600, got ${afterReload.bodyBg}`);
        });
      },
    },
    {
      id: "T1-F02-04",
      feature: "F2",
      name: "Dark theme persists across reload with dark surface luminance",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const initial = await page.getThemeSnapshot();
          if (initial.attr !== "dark") {
            await clickThemeToggle(page);
          }
          await page.reload();
          const snap = await page.getThemeSnapshot();
          assert.equal(snap.attr, "dark");
          assert.ok(snap.bodyBgSum < 120, `Expected dark bg RGB sum < 120, got ${snap.bodyBg}`);
        });
      },
    },
    {
      id: "T1-F02-05",
      feature: "F2",
      name: "Monospace font token resolves on code/pre distinct from body sans-serif",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const fonts = await page.evaluate(() => {
            const codeEl = document.querySelector("pre, code");
            return {
              bodyFont: getComputedStyle(document.body).fontFamily,
              codeFont: codeEl ? getComputedStyle(codeEl).fontFamily : null,
            };
          });
          assert.ok(fonts.codeFont, "Expected code/pre element on /docs");
          assert.notEqual(fonts.codeFont, fonts.bodyFont, "Code font must differ from body font");
          assert.match(fonts.codeFont.toLowerCase(), /mono|consolas|fira|jetbrains|courier/);
        });
      },
    },

    // =========================================================================
    // F3: Global Shell, Responsive Navigation & UI Primitives
    // =========================================================================
    {
      id: "T1-F03-01",
      feature: "F3",
      name: "Desktop shell renders semantic landmarks and unoccluded primary nav links",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const landmarks = await page.evaluate(() => ({
            header: Boolean(document.querySelector("header, [role='banner']")),
            nav: Boolean(document.querySelector("nav, [role='navigation']")),
            main: Boolean(document.querySelector("main, [role='main']")),
            footer: Boolean(document.querySelector("footer, [role='contentinfo']")),
          }));
          assert.deepEqual(landmarks, { header: true, nav: true, main: true, footer: true });
          for (const href of ["/", "/pricing", "/docs", "/security", "/login"]) {
            const link = page.byLinkHref(href, { within: "header" });
            const q = await page.queryAll(link);
            assert.ok(q.length > 0, `Header link ${href} must be visible`);
            await page.assertElementVisibleAndUnoccluded(link, `header link ${href}`);
          }
        });
      },
    },
    {
      id: "T1-F03-02",
      feature: "F3",
      name: "Active navigation link carries aria-current='page'",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const pricingLink = await page.findLinkByHref("/pricing", { within: "header" });
          assert.ok(pricingLink.found);
          assert.equal(pricingLink.first.ariaCurrent, "page");
        });
      },
    },
    {
      id: "T1-F03-03",
      feature: "F3",
      name: "Mobile 375x812 menu toggle opens drawer with visible unoccluded nav links",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          await page.goto("/");
          const toggle = await openMobileDrawer(page);
          const after = await page.queryAll(toggle);
          assert.equal(after[0].ariaExpanded, "true");
          const pricingLink = page.byLinkHref("/pricing");
          const found = await page.queryAll(pricingLink);
          assert.ok(found.length > 0, "Pricing link must become visible in mobile drawer");
          await page.assertElementVisibleAndUnoccluded(pricingLink, "mobile drawer /pricing");
        });
      },
    },
    {
      id: "T1-F03-04",
      feature: "F3",
      name: "Pressing Escape closes open mobile drawer",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          await page.goto("/");
          const toggle = await openMobileDrawer(page);
          assert.equal((await page.queryAll(toggle))[0].ariaExpanded, "true");
          await page.pressKey("Escape");
          const closed = await page.queryAll(toggle);
          assert.equal(closed[0].ariaExpanded, "false");
        });
      },
    },
    {
      id: "T1-F03-05",
      feature: "F3",
      name: "Footer renders multi-column navigation links including supporting and error routes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          for (const href of ["/docs", "/pricing", "/security", "/changelog", "/contact", "/legal"]) {
            const link = await page.findLinkByHref(href, { within: "footer" });
            assert.ok(link.found, `Footer must link to ${href}`);
          }
          const anyErrLink = await page.findLinkByHref(/^\/(403|404|500)/, { within: "footer" });
          assert.ok(anyErrLink.found, "Footer should link to error/status recovery pages");
        });
      },
    },

    // =========================================================================
    // F4: Client-Side Router, Legacy Hash Compatibility & ErrorBoundary
    // =========================================================================
    {
      id: "T1-F04-01",
      feature: "F4",
      name: "SPA link navigation updates pathname and heading without full reload",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          await page.evaluate(() => {
            window.__spaMarker = "alive";
          });
          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          assert.equal((await page.getLocation()).pathname, "/pricing");
          assert.equal(await page.evaluate(() => window.__spaMarker), "alive");
          await page.click(page.byLinkHref("/docs", { within: "header" }));
          assert.equal((await page.getLocation()).pathname, "/docs");
          assert.equal(await page.evaluate(() => window.__spaMarker), "alive");
        });
      },
    },
    {
      id: "T1-F04-02",
      feature: "F4",
      name: "Browser Back and Forward navigate between SPA routes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          await page.click(page.byLinkHref("/docs", { within: "header" }));
          assert.equal((await page.getLocation()).pathname, "/docs");
          await page.goBack();
          assert.equal((await page.getLocation()).pathname, "/pricing");
          await page.goForward();
          assert.equal((await page.getLocation()).pathname, "/docs");
        });
      },
    },
    {
      id: "T1-F04-03",
      feature: "F4",
      name: "Direct deep-link load to /pricing and /docs succeeds with zero console errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /bang gia|pricing|goi/i)).found, true);

          await page.goto("/docs");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /tai lieu|docs|quickstart/i)).found, true);
        });
      },
    },
    {
      id: "T1-F04-04",
      feature: "F4",
      name: "Legacy #/repo/<id>?node=...&view=impact deep link bridges into Core without 404",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/#/repo/demo-repo?node=app/core.py::run&view=impact");
          const loc = await page.getLocation();
          const body = normText(await page.getBodyText());
          assert.ok(loc.pathname.startsWith("/app") || loc.hash.includes("#/repo/"), `Unexpected URL: ${loc.href}`);
          assert.doesNotMatch(body, /404|khong tim thay trang/);
          assert.deepEqual(page.consoleErrors, []);
          assert.deepEqual(page.pageErrors, []);
        });
      },
    },
    {
      id: "T1-F04-05",
      feature: "F4",
      name: "Unknown route renders 404 recovery view with zero uncaught errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/route-khong-ton-tai-123");
          page.assertCleanNonCore();
          const h = await page.findByRole("heading", /404|khong tim thay/i);
          assert.equal(h.found, true, "Expected 404 heading on unknown route");
        });
      },
    },

    // =========================================================================
    // F5: Client-Side Auth Store & Pure Validation Engine
    // =========================================================================
    {
      id: "T1-F05-01",
      feature: "F5",
      name: "Invalid email on /login triggers inline error, aria-invalid, and null session",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          const email = page.byInput({ type: "email" });
          await page.fill(email, "not-an-email", { blur: true });
          await page.click(page.byRole("button", /dang nhap/i));
          const info = await page.queryAll(email);
          assert.equal(info[0].ariaInvalid, "true");
          const alert = await page.findByRole("alert");
          assert.equal(alert.found, true);
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
        });
      },
    },
    {
      id: "T1-F05-02",
      feature: "F5",
      name: "Weak password displays weak strength label and blocks registration",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          const pwd = page.byInput({ type: "password", index: 0 });
          await page.fill(pwd, "abc");
          const body = normText(await page.getBodyText());
          assert.match(body, /\byeu\b|weak/);
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
        });
      },
    },
    {
      id: "T1-F05-03",
      feature: "F5",
      name: "Strong password updates meter to strong and confirm mismatch shows error",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          const pwd = page.byInput({ type: "password", index: 0 });
          const confirm = page.byInput({ type: "password", index: 1 });
          await page.fill(pwd, "Strong@2026");
          const body = normText(await page.getBodyText());
          assert.match(body, /\bmanh\b|strong/);
          await page.fill(confirm, "Strong@9999", { blur: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i));
          const bodyAfter = normText(await page.getBodyText());
          assert.match(bodyAfter, /khong khop|mismatch/);
        });
      },
    },
    {
      id: "T1-F05-04",
      feature: "F5",
      name: "Demo Quick Login populates ce.auth.session and updates header CTA",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          const raw = await page.evaluate(() => localStorage.getItem("ce.auth.session"));
          assert.ok(raw);
          assert.equal(JSON.parse(raw).email, "admin@acme.vn");
          await assertAuthenticatedHeaderProfile(page);
        });
      },
    },
    {
      id: "T1-F05-05",
      feature: "F5",
      name: "Authenticated session persists across page reload and grants /profile access",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "developer");
          await page.goto("/profile");
          await page.reload();
          assert.equal((await page.getLocation()).pathname, "/profile");
          const body = normText(await page.getBodyText());
          assert.match(body, /dev@acme\.vn|tran hai dang/);
        });
      },
    },

    // =========================================================================
    // F6: Home / Landing Page (/)
    // =========================================================================
    {
      id: "T1-F06-01",
      feature: "F6",
      name: "Home renders hero h1, primary CTA, and zero console/network errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          page.assertCleanNonCore();
          const h1 = await page.findByRole("heading", /.+/);
          assert.ok(h1.found);
          const cta = await page.findLinkByHref(/^\/(register|app)/, { within: "main" });
          assert.ok(cta.found, "Home hero must provide CTA to /register or /app");
        });
      },
    },
    {
      id: "T1-F06-02",
      feature: "F6",
      name: "Interactive Call Graph preview updates inspector when clicking nodes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const nodePattern = /handle_|resolve_|parse_|analyze_|verify_|record_|webhook|\.py|::|mcp:tool:/i;
          const nodeButtons = await page.findByRole("button", nodePattern, { within: "main" });
          assert.ok(nodeButtons.count >= 2, `Expected >=2 interactive graph node buttons, got ${nodeButtons.count}`);
          const beforeText = await getMainText(page);
          await page.click(page.byRole("button", nodePattern, { within: "main", index: 1 }));
          const afterText = await getMainText(page);
          assert.notEqual(afterText, beforeText, "Clicking interactive graph node must update inspector output");
          assert.match(normText(afterText), /caller|callee|confidence|high|medium|blast|phu thuoc|goi|do tin cay/);
        });
      },
    },
    {
      id: "T1-F06-03",
      feature: "F6",
      name: "Home workflow tabs switch aria-selected and panel content",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const tabs = await page.findByRole("tab", /.*/, { within: "main" });
          assert.ok(tabs.count >= 3, `Expected >=3 workflow tabs on Home, got ${tabs.count}`);
          const secondTab = page.byRole("tab", /.*/, { within: "main", index: 1 });
          await page.click(secondTab);
          const after = await page.queryAll(secondTab);
          assert.equal(after[0].ariaSelected, "true");
        });
      },
    },
    {
      id: "T1-F06-04",
      feature: "F6",
      name: "Quickstart copy button triggers copied feedback without error",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const copyBtn = page.byRole("button", /sao chep|copy/i, { within: "main" });
          const q = await page.queryAll(copyBtn);
          assert.ok(q.length > 0, "Expected Copy button on Home quickstart");
          await page.click(copyBtn);
          const body = normText(await page.getBodyText());
          assert.match(body, /da sao chep|copied/);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T1-F06-05",
      feature: "F6",
      name: "Home displays 4 capability pillars (AST, Impact, MCP, KMS BYOK) and bottom CTA",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const mainText = normText(await getMainText(page));
          for (const kw of [/tree-sitter|ast/, /impact|tac dong|blast/, /mcp/, /kms|byok/]) {
            assert.match(mainText, kw, `Home <main> missing capability pillar ${kw}`);
          }
          const ctas = await page.findLinkByHref(/^\/(register|pricing|app)/, { within: "main" });
          assert.ok(ctas.count >= 2, `Expected hero & bottom CTAs inside Home <main>, got ${ctas.count}`);
        });
      },
    },

    // =========================================================================
    // F7: Pricing Page (/pricing)
    // =========================================================================
    {
      id: "T1-F07-01",
      feature: "F7",
      name: "Pricing renders 4 SaaS tiers (Starter/Free, Pro, Teams, Enterprise)",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          page.assertCleanNonCore();
          const body = normText(await page.getBodyText());
          for (const kw of [/starter|free|mien phi/, /\bpro\b/, /\bteams\b/, /enterprise/]) {
            assert.match(body, kw, `Pricing tier missing: ${kw}`);
          }
        });
      },
    },
    {
      id: "T1-F07-02",
      feature: "F7",
      name: "Monthly/Annual toggle (-20%) updates paid tier displayed prices",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const beforeText = await page.getBodyText();
          const toggle = page.byRole("button", /hang nam|annual|-20%/i, { within: "main" });
          const switchBtn = (await page.queryAll(toggle)).length
            ? toggle
            : page.byRole("switch", /.*/, { within: "main" });
          await page.click(switchBtn);
          const afterText = await page.getBodyText();
          assert.notEqual(afterText, beforeText, "Toggling billing cycle must update displayed prices");
        });
      },
    },
    {
      id: "T1-F07-03",
      feature: "F7",
      name: "Teams seat estimator recalculates total when seats increase from 2 to 5",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const seatInput = page.byInput({ type: "number", within: "main" });
          const found = await page.queryAll(seatInput);
          assert.ok(found.length > 0, "Expected numeric Teams seat estimator input on /pricing");
          const beforeText = await page.getBodyText();
          await page.fill(seatInput, "5");
          const afterText = await page.getBodyText();
          assert.notEqual(afterText, beforeText, "Changing seat count to 5 must update Teams total cost");
        });
      },
    },
    {
      id: "T1-F07-04",
      feature: "F7",
      name: "Pro CTA navigates to /register?plan=pro and shows Pro badge",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          await page.click(page.byLinkHref(/\/register\?plan=pro/i, { within: "main" }));
          const loc = await page.getLocation();
          assert.equal(loc.pathname, "/register");
          assert.match(loc.search, /plan=pro/i);
          assert.match(normText(await page.getBodyText()), /\bpro\b/);
        });
      },
    },
    {
      id: "T1-F07-05",
      feature: "F7",
      name: "FAQ accordion expands answer panel on click",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const faqBtn = page.byCss('main button[aria-expanded="false"]');
          const q = await page.queryAll(faqBtn);
          assert.ok(q.length > 0, "Expected collapsed FAQ accordion button on /pricing");
          await page.click(faqBtn);
          const expanded = await page.queryAll(page.byCss('main button[aria-expanded="true"]'));
          assert.ok(expanded.length > 0, "Clicking FAQ button must set aria-expanded='true'");
        });
      },
    },

    // =========================================================================
    // F8: Documentation Page (/docs & /docs/:slug)
    // =========================================================================
    {
      id: "T1-F08-01",
      feature: "F8",
      name: "Docs page renders chapter sidebar, article heading, code blocks, and TOC",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          page.assertCleanNonCore();
          const headings = await page.findByRole("heading", /.+/, { within: "main" });
          assert.ok(headings.count >= 2, `Expected >=2 headings inside /docs <main>, got ${headings.count}`);
          const hasCode = await page.evaluate(() => document.querySelectorAll("main pre, main code").length > 0);
          assert.equal(hasCode, true, "Expected <pre> or <code> block inside /docs <main>");
        });
      },
    },
    {
      id: "T1-F08-02",
      feature: "F8",
      name: "Clicking Docs sidebar chapter updates URL and active chapter article",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const beforeText = await page.getBodyText();
          const chapterLink = page.byLinkHref(/\/docs\/[a-z0-9-]+/i, { within: "main", index: 2 });
          const q = await page.queryAll(chapterLink);
          if (q.length > 0) {
            await page.click(chapterLink);
          } else {
            await page.click(page.byRole("button", /impact|kms|byok|ast/i, { within: "main" }));
          }
          const loc = await page.getLocation();
          const afterText = await page.getBodyText();
          assert.ok(loc.pathname !== "/docs" || afterText !== beforeText, "Chapter selection must switch content");
        });
      },
    },
    {
      id: "T1-F08-03",
      feature: "F8",
      name: "Docs live search filters chapters for 'MCP'",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const beforeLinks = await page.findLinkByHref(/\/docs\/[a-z0-9-]+/i, { within: "main" });
          assert.ok(beforeLinks.count >= 5, `Expected >=5 chapter links on /docs, got ${beforeLinks.count}`);
          const searchInput = page.byInput({ type: "search", within: "main" });
          const fallbackInput = page.byInput({ placeholder: /tim|search|loc/i, within: "main" });
          const target = (await page.queryAll(searchInput)).length > 0 ? searchInput : fallbackInput;
          await page.fill(target, "MCP");
          const mainText = normText(await getMainText(page));
          assert.match(mainText, /mcp/);
          const afterLinks = await page.findLinkByHref(/\/docs\/[a-z0-9-]+/i, { within: "main" });
          assert.ok(
            afterLinks.count >= 1 && afterLinks.count < beforeLinks.count,
            `Expected filtered MCP chapter links (< ${beforeLinks.count}), got ${afterLinks.count}`,
          );
          const hasMcpLink = afterLinks.items.some((it) => /mcp/i.test(normText(`${it.href} ${it.name} ${it.text}`)));
          assert.equal(hasMcpLink, true, "Filtered /docs chapters must include MCP chapter");
          const stillHasQuickstart = afterLinks.items.some((it) =>
            /quickstart|bat dau nhanh/i.test(normText(`${it.href} ${it.name} ${it.text}`)),
          );
          assert.equal(stillHasQuickstart, false, "Docs search for 'MCP' must hide unrelated Quickstart chapter link");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T1-F08-04",
      feature: "F8",
      name: "Interactive MCP Config Generator switches client (Claude Code -> Cursor) and updates valid JSON",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const beforeJson = await extractJsonCodeBlocks(page);
          const cursorBtn = page.byRole("button", /cursor/i, { within: "main" });
          if ((await page.queryAll(cursorBtn)).length > 0) {
            await page.click(cursorBtn);
          } else {
            await page.select(page.byInput({ tagName: "select", within: "main" }), "cursor");
          }
          const afterJson = await extractJsonCodeBlocks(page);
          assert.ok(afterJson.length > 0, "Expected valid JSON block in MCP Config Generator");
          assert.notEqual(
            JSON.stringify(afterJson),
            JSON.stringify(beforeJson),
            "Switching client must update generated MCP JSON",
          );
        });
      },
    },
    {
      id: "T1-F08-05",
      feature: "F8",
      name: "Docs code block Copy button shows copied feedback",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const copyBtn = page.byRole("button", /sao chep|copy/i, { within: "main" });
          await page.click(copyBtn);
          assert.match(normText(await page.getBodyText()), /da sao chep|copied/);
        });
      },
    },

    // =========================================================================
    // F9: Supporting Pages (/security, /changelog, /contact, /legal)
    // =========================================================================
    {
      id: "T1-F09-01",
      feature: "F9",
      name: "Security page renders Zero-Code Storage & KMS BYOK architecture",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/security");
          page.assertCleanNonCore();
          const mainText = normText(await getMainText(page));
          assert.match(mainText, /zero-code|khong luu ma nguon|khong luu noi dung/);
          assert.match(mainText, /kms|byok/);
        });
      },
    },
    {
      id: "T1-F09-02",
      feature: "F9",
      name: "Changelog filters releases and shows service health status",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/changelog");
          page.assertCleanNonCore();
          const beforeText = await getMainText(page);
          const filterBtn = page.byRole("button", /security|bao mat|mcp/i, { within: "main" });
          await page.click(filterBtn);
          const afterText = await getMainText(page);
          assert.notEqual(afterText, beforeText, "Filtering changelog must update list");
          assert.match(normText(afterText), /hoat dong|operational|trang thai|health/);
        });
      },
    },
    {
      id: "T1-F09-03",
      feature: "F9",
      name: "Contact page validates and submits enterprise inquiry with confirmation",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/contact");
          page.assertCleanNonCore();
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Lê Minh Enterprise");
          await page.fill(page.byInput({ type: "email", within: "main" }), "cto@corp.vn");
          await page.fill(page.byInput({ label: /cong ty|to chuc|company/i, within: "main" }), "Corp VN");
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          const body = normText(await page.getBodyText());
          assert.match(body, /da nhan|thanh cong|cam on|xac nhan/);
        });
      },
    },
    {
      id: "T1-F09-04",
      feature: "F9",
      name: "Legal page switches between Terms and Privacy tabs",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/legal");
          page.assertCleanNonCore();
          const tabs = await page.findByRole("tab", /.*/, { within: "main" });
          assert.ok(tabs.count >= 2, "Expected Terms and Privacy tabs on /legal");
          const tab2 = page.byRole("tab", /.*/, { within: "main", index: 1 });
          await page.click(tab2);
          assert.equal((await page.queryAll(tab2))[0].ariaSelected, "true");
        });
      },
    },
    {
      id: "T1-F09-05",
      feature: "F9",
      name: "All 4 supporting pages emit zero console errors and zero /api/me requests",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const route of ["/security", "/changelog", "/contact", "/legal"]) {
            await page.goto(route);
            page.assertCleanNonCore();
          }
        });
      },
    },

    // =========================================================================
    // F10: Login Page (/login)
    // =========================================================================
    {
      id: "T1-F10-01",
      feature: "F10",
      name: "Valid seeded credentials sign in and redirect with active session",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInWithCredentials(page, "admin@acme.vn", "Demo@1234");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "session stored after login" },
          );
          const loc = await page.getLocation();
          assert.notEqual(loc.pathname, "/login");
        });
      },
    },
    {
      id: "T1-F10-02",
      feature: "F10",
      name: "Show/hide password toggle switches input type between password and text",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          const pwd = page.byInput({ type: "password" });
          assert.ok((await page.queryAll(pwd)).length > 0);
          const toggle = page.byRole("button", /hien|an|mat khau|show|hide/i, { within: "main" });
          await page.click(toggle);
          const asText = await page.queryAll(page.byInput({ type: "text", label: /mat khau/i }));
          const anyText = asText.length > 0 ? asText : await page.queryAll(page.byInput({ type: "text" }));
          assert.ok(anyText.length > 0, "Password input must change to type='text'");
          await page.click(toggle);
          assert.ok((await page.queryAll(page.byInput({ type: "password" }))).length > 0);
        });
      },
    },
    {
      id: "T1-F10-03",
      feature: "F10",
      name: "Wrong password shows Vietnamese error alert and keeps user on /login",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInWithCredentials(page, "admin@acme.vn", "Wrong@999");
          assert.equal((await page.getLocation()).pathname, "/login");
          const body = normText(await page.getBodyText());
          assert.match(body, /sai|khong chinh xac|khong dung/);
        });
      },
    },
    {
      id: "T1-F10-04",
      feature: "F10",
      name: "1-click Demo Quick Login (Developer) signs in as dev@acme.vn",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "developer");
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.email, "dev@acme.vn");
          assert.equal(session.role, "developer");
        });
      },
    },
    {
      id: "T1-F10-05",
      feature: "F10",
      name: "Login page provides working /register, /forgot-password links, and SSO mock buttons",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          assert.equal((await page.findLinkByHref("/register", { within: "main" })).found, true);
          assert.equal((await page.findLinkByHref("/forgot-password", { within: "main" })).found, true);
          const ssoBtn = page.byRole("button", /github|sso/i, { within: "main" });
          assert.ok((await page.queryAll(ssoBtn)).length > 0, "Expected mocked GitHub/SSO button");
          await page.click(ssoBtn);
          page.assertCleanNonCore();
        });
      },
    },

    // =========================================================================
    // F11: Register & Workspace Onboarding (/register)
    // =========================================================================
    {
      id: "T1-F11-01",
      feature: "F11",
      name: "Company name generates live Vietnamese-safe tenant slug preview",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "Công ty ABC Tech");
          const body = normText(await page.getBodyText());
          assert.match(body, /cong-ty-abc-tech/);
        });
      },
    },
    {
      id: "T1-F11-02",
      feature: "F11",
      name: "Register page displays selected plan badge from ?plan=pro",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register?plan=pro");
          assert.match(normText(await page.getBodyText()), /\bpro\b/);
        });
      },
    },
    {
      id: "T1-F11-03",
      feature: "F11",
      name: "Valid registration creates workspace session and redirects cleanly",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register?plan=pro");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Nguyễn Minh");
          await page.fill(page.byInput({ type: "email", within: "main" }), "minh@techvn.vn");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "TechVN");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "TechVN@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "TechVN@2026");
          await page.click(page.byRole("checkbox", /.*/, { within: "main" }), { allowDomClick: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "session created on register" },
          );
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.email, "minh@techvn.vn");
          assert.equal(session.tenantSlug, "techvn");
        });
      },
    },
    {
      id: "T1-F11-04",
      feature: "F11",
      name: "Register blocks submission if Terms checkbox is unchecked",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Nguyễn An");
          await page.fill(page.byInput({ type: "email", within: "main" }), "an@beta.vn");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "Beta");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "TechVN@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "TechVN@2026");
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
          assert.match(normText(await page.getBodyText()), /dieu khoan|dong y/);
        });
      },
    },
    {
      id: "T1-F11-05",
      feature: "F11",
      name: "Register rejects already-seeded email admin@acme.vn without overwriting",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "Fake Admin");
          await page.fill(page.byInput({ type: "email", within: "main" }), "admin@acme.vn");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "Fake Co");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "TechVN@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "TechVN@2026");
          await page.click(page.byRole("checkbox", /.*/, { within: "main" }), { allowDomClick: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
          assert.match(normText(await page.getBodyText()), /da duoc dang ky|da ton tai/);
        });
      },
    },

    // =========================================================================
    // F12: Forgot Password 3-Step Flow (/forgot-password)
    // =========================================================================
    {
      id: "T1-F12-01",
      feature: "F12",
      name: "Forgot password Step 1 advances to Step 2 OTP view",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const body = normText(await page.getBodyText());
          assert.match(body, /otp|ma xac thuc|6 chu so/);
        });
      },
    },
    {
      id: "T1-F12-02",
      feature: "F12",
      name: "Forgot password Step 2 accepts 6-digit OTP and advances to Step 3",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const body = await getMainText(page);
          const codeMatch = body.match(/\b(\d{6})\b/);
          const otp = codeMatch ? codeMatch[1] : "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          const pwds = await page.findInput({ type: "password" });
          assert.ok(pwds.count >= 2, "Step 3 must render new password and confirm password inputs");
        });
      },
    },
    {
      id: "T1-F12-03",
      feature: "F12",
      name: "Forgot password Step 3 completes reset and navigates to /login?reset=success",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const body = await getMainText(page);
          const otp = body.match(/\b(\d{6})\b/)?.[1] ?? "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "NewPass@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "NewPass@2026");
          await page.click(page.byRole("button", /dat lai|cap nhat|luu|xac nhan/i, { within: "main" }));
          const loc = await page.getLocation();
          const afterBody = normText(await getMainText(page));
          assert.ok(loc.pathname === "/login" || /thanh cong/.test(afterBody));
        });
      },
    },
    {
      id: "T1-F12-04",
      feature: "F12",
      name: "User can log in with newly reset password persisted in ce.auth.users",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const otp = (await getMainText(page)).match(/\b(\d{6})\b/)?.[1] ?? "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "NewPass@2026");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "NewPass@2026");
          await page.click(page.byRole("button", /dat lai|cap nhat|luu|xac nhan/i, { within: "main" }));
          await signInWithCredentials(page, "dev@acme.vn", "NewPass@2026");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "login with reset password" },
          );
        });
      },
    },
    {
      id: "T1-F12-05",
      feature: "F12",
      name: "Forgot password Step 1 shows admin-managed note and Step 2 enforces resend cooldown",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          assert.match(normText(await page.getBodyText()), /quan tri|admin|sso|enterprise/);
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const resend = await page.findByRole("button", /gui lai/i, { within: "main" });
          assert.ok(resend.found, "Expected resend OTP button on Step 2");
          assert.equal(resend.first.disabled, true, "Resend OTP button must initially enforce cooldown");
        });
      },
    },

    // =========================================================================
    // F13: User Profile & Workspace Hub (/profile)
    // =========================================================================
    {
      id: "T1-F13-01",
      feature: "F13",
      name: "Visiting /profile signed out redirects to /login?returnTo=/profile",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/profile");
          const loc = await page.getLocation();
          assert.equal(loc.pathname, "/login");
          assert.match(loc.search, /(returnTo|redirect)=%2Fprofile|(returnTo|redirect)=\/profile/i);
        });
      },
    },
    {
      id: "T1-F13-02",
      feature: "F13",
      name: "Profile Tab 1 edits display name and persists across page reload",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "developer");
          await page.goto("/profile");
          const nameInput = page.byInput({ label: /ho.*ten|ten hien thi|name/i, within: "main" });
          await page.fill(nameInput, "Trần Đăng QA");
          await page.click(page.byRole("button", /luu|cap nhat/i, { within: "main" }));
          await page.reload();
          assert.match(normText(await page.getBodyText()), /tran dang qa/);
        });
      },
    },
    {
      id: "T1-F13-03",
      feature: "F13",
      name: "Profile Tab 2 toggles MFA recovery codes and supports revoking secondary session",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /bao mat|mfa/i, { within: "main" }));
          const mfaToggle = page.byRole("button", /bat.*2fa|bat.*mfa|kich hoat|bat xac thuc/i, { within: "main" });
          if ((await page.queryAll(mfaToggle)).length > 0) {
            await page.click(mfaToggle);
          } else {
            await page.click(page.byRole("switch", /.*/, { within: "main" }), { allowDomClick: true });
          }
          const body = normText(await getMainText(page));
          assert.match(body, /khoi phuc|recovery|2fa|mfa/);
          await clickNonCurrentSessionRevoke(page);
        });
      },
    },
    {
      id: "T1-F13-04",
      feature: "F13",
      name: "Profile Tab 3 creates MCP token, shows copyable secret once, and revokes it",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /api|mcp|token/i, { within: "main" }));
          await page.fill(page.byInput({ label: /ten token|nhan|name/i, within: "main" }), "CI Bot");
          await page.click(page.byRole("button", /tao token|tao moi/i, { within: "main" }));
          const bodyAfterCreate = await page.getBodyText();
          assert.match(bodyAfterCreate, /CI Bot/);
          assert.match(bodyAfterCreate, /ce_mcp_live_/);
          const revokeBtns = await page.findByRole("button", /thu hoi|xoa|revoke/i, { within: "main" });
          assert.ok(revokeBtns.count >= 1);
          await page.click(page.byRole("button", /thu hoi|xoa|revoke/i, { within: "main", index: 0 }));
          assert.doesNotMatch(await page.getBodyText(), /CI Bot/);
        });
      },
    },
    {
      id: "T1-F13-05",
      feature: "F13",
      name: "Profile Tab 4 shows plan/BYOK info and Sign Out clears active session",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /goi|billing|dich vu/i, { within: "main" }));
          assert.match(normText(await getMainText(page)), /byok|kms|pro|teams|starter|enterprise/);
          await page.click(page.byRole("button", /dang xuat/i));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
          assert.equal((await page.findLinkByHref("/login", { within: "header" })).found, true);
        });
      },
    },

    // =========================================================================
    // F14: Error Pages (/403, /404, /500, *)
    // =========================================================================
    {
      id: "T1-F14-01",
      feature: "F14",
      name: "/403 renders RBAC denial heading and recovery links",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/403");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /403|khong co quyen|tu choi/i)).found, true);
          assert.equal((await page.findLinkByHref("/", { within: "main" })).found, true);
        });
      },
    },
    {
      id: "T1-F14-02",
      feature: "F14",
      name: "/404 renders not-found / tenant privacy copy and recovery links",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/404");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /404|khong tim thay/i)).found, true);
          assert.equal((await page.findLinkByHref("/", { within: "main" })).found, true);
        });
      },
    },
    {
      id: "T1-F14-03",
      feature: "F14",
      name: "/500 renders offline/degraded recovery view with Retry and /changelog link",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/500");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /500|su co|gian doan/i)).found, true);
          assert.equal((await page.findByRole("button", /thu lai|retry/i, { within: "main" })).found, true);
          assert.equal((await page.findLinkByHref("/changelog", { within: "main" })).found, true);
        });
      },
    },
    {
      id: "T1-F14-04",
      feature: "F14",
      name: "Clicking primary recovery link on /404 returns to Home / cleanly",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/404");
          await page.click(page.byLinkHref("/", { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T1-F14-05",
      feature: "F14",
      name: "Clicking /changelog link from /500 navigates to service status view",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/500");
          await page.click(page.byLinkHref("/changelog", { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/changelog");
          page.assertCleanNonCore();
        });
      },
    },

    // =========================================================================
    // F15: Non-Core <-> Core Handoff Bridge (/app & #/repo/...)
    // =========================================================================
    {
      id: "T1-F15-01",
      feature: "F15",
      name: "/app renders Core Bridge / Sandbox offline with zero console/page/api errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          page.assertCleanNonCore();
          assert.match(normText(await page.getBodyText()), /sandbox|explorer|repo/);
        });
      },
    },
    {
      id: "T1-F15-02",
      feature: "F15",
      name: "/app displays sandbox repositories and interactive graph/impact preview",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          const body = normText(await page.getBodyText());
          assert.match(body, /graph|impact|call|ast|repo/);
          const interactive = await page.findByRole("button", /.+/, { within: "main" });
          assert.ok(interactive.count >= 1);
        });
      },
    },
    {
      id: "T1-F15-03",
      feature: "F15",
      name: "/app provides return navigation back to Non-Core (/, /docs, or /profile)",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          const returnLink = page.byLinkHref(/^\/($|docs|pricing|profile)/);
          const found = await page.queryAll(returnLink);
          assert.ok(found.length > 0, "/app must provide a return link to Non-Core pages");
          await page.click(returnLink);
          const loc = await page.getLocation();
          assert.notEqual(loc.pathname, "/app");
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T1-F15-04",
      feature: "F15",
      name: "/#/repo/sample?node=main.py::run&view=graph preserves deep-link context without 404",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/#/repo/sample?node=main.py::run&view=graph");
          const loc = await page.getLocation();
          assert.ok(loc.hash.includes("repo/sample") || loc.pathname === "/app");
          assert.doesNotMatch(normText(await page.getBodyText()), /404|khong tim thay trang/);
          assert.deepEqual(page.consoleErrors, []);
          assert.deepEqual(page.pageErrors, []);
        });
      },
    },
    {
      id: "T1-F15-05",
      feature: "F15",
      name: "Live API mode probe handles offline backend gracefully without uncaught exceptions",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          const liveBtn = page.byRole("button", /live|api that|ket noi backend|che do live/i);
          const found = await page.queryAll(liveBtn);
          assert.ok(found.length > 0, "Expected Live API mode toggle/probe button on /app");
          await page.click(liveBtn);
          await page.settle(300);
          const mainText = await getMainText(page);
          assert.ok(mainText.length > 50, "/app <main> must remain rendered after offline Live API probe");
          assert.deepEqual(page.pageErrors, [], "Offline backend probe must not throw uncaught exceptions");
        });
      },
    },

    // =========================================================================
    // F16: New Core Graph Queries (TestsFor, FileNeighbors, Trace, Overview) & Responsive 360/768/1280
    // =========================================================================
    {
      id: "T1-F16-01",
      feature: "F16",
      name: "/app?demo=1 renders all new core views (Impact entries/tests, Tests, Neighbors, Trace, Overview) offline with 0 /api/* requests",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app?demo=1");
          page.assertCleanNonCore();

          // Scan metadata (7-char commit_sha & scanned_at) + entry_decorator in detail panel
          const bodyInit = normText(await page.getBodyText());
          assert.match(bodyInit, /a91f4c2/, "Expected 7-char commit_sha on /app?demo=1");
          assert.match(bodyInit, /@router\.post/, "Expected entry_decorator on handle_checkout");

          // Impact tab shows affected_tests_total & affected_entries by decorator
          await page.click(page.byRole("tab", /^impact$/i, { within: "main" }));
          const impactText = normText(await getMainText(page));
          assert.match(impactText, /bai test bi anh huong/);
          assert.match(impactText, /@router\.post/);

          // Tests tab shows test list, distance, confidence, limitations, and navigates to test node on click
          await page.click(page.byRole("tab", /bai test/i, { within: "main" }));
          const testsText = normText(await getMainText(page));
          assert.match(testsText, /test_checkout_ok/);
          assert.match(testsText, /1 buoc/);
          assert.match(testsText, /gioi han cua ket qua|limitations/);

          // File neighbors tab shows outgoing ("Phụ thuộc vào") & incoming ("Được phụ thuộc bởi") with edge/call counts, import & via MCP
          await page.click(page.byRole("tab", /phu thuoc file/i, { within: "main" }));
          const nbText = normText(await getMainText(page));
          assert.match(nbText, /phu thuoc vao/);
          assert.match(nbText, /duoc phu thuoc boi/);
          assert.match(nbText, /qua mcp/);
          assert.match(nbText, /canh/);
          assert.match(nbText, /cho goi/);

          // Trace tab shows shortest call path or explicit "Không có đường trong N bước"
          await page.click(page.byRole("tab", /^trace$/i, { within: "main" }));
          const traceText = normText(await getMainText(page));
          assert.match(traceText, /duong #1|khong co duong trong/);

          // Overview tab shows architecture hotspots, import cycles, and dead-code "ứng viên để xem lại" + visible limitations
          await page.click(page.byRole("tab", /tong quan repo/i, { within: "main" }));
          const ovText = normText(await getMainText(page));
          assert.match(ovText, /diem nong|hotspots/);
          assert.match(ovText, /vong import/);
          assert.match(ovText, /ung vien de xem lai/);
          assert.match(ovText, /verify_webhook_sig/);
          assert.match(ovText, /gioi han cua ket qua|limitations/);

          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T1-F16-02",
      feature: "F16",
      name: "Core ExplorerPage renders empty states, test/entry badges, and visible limitations for TestsFor, FileNeighbors, Trace, and RepoOverview",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app?demo=1");
          // Install mock fetch for Live Core ExplorerPage testing empty states + limitations
          await page.evaluate(() => {
            const rootNode = {
              id: "pkg/mod.py::test_isolated",
              kind: "function",
              name: "test_isolated",
              path: "pkg/mod.py",
              parent_id: "pkg/mod.py",
              qualname: "test_isolated",
              line: 10,
              end_line: 20,
              has_error: false,
              has_children: false,
              decorators: ["router.get"],
              entry_decorator: "router.get",
              is_test: true,
            };
            const fileNode = {
              id: "pkg/mod.py",
              kind: "file",
              name: "mod.py",
              path: "pkg/mod.py",
              parent_id: ".",
              qualname: null,
              line: 1,
              end_line: 30,
              has_error: false,
              has_children: false,
              decorators: [],
              entry_decorator: null,
              is_test: false,
            };
            const targetNode = {
              id: "pkg/other.py::unreachable",
              kind: "function",
              name: "unreachable",
              path: "pkg/other.py",
              parent_id: "pkg/other.py",
              qualname: "unreachable",
              line: 1,
              end_line: 5,
              has_error: false,
              has_children: false,
              decorators: [],
              entry_decorator: null,
              is_test: false,
            };
            window.fetch = async (input) => {
              const url = String(input);
              const jsonResp = (body, status = 200) =>
                new Response(JSON.stringify(body), {
                  status,
                  headers: { "content-type": "application/json" },
                });
              if (url.includes("/api/health")) return jsonResp({ status: "ok" });
              if (url.includes("/api/me")) {
                return jsonResp({
                  id: "u1",
                  email: "test@local",
                  role: "admin",
                  tenant_id: "t1",
                  auth: "test-account",
                });
              }
              if (url.includes("/tree")) return jsonResp([fileNode]);
              if (url.includes("/node?")) return jsonResp(rootNode);
              if (url.includes("/code?")) {
                return jsonResp({
                  path: "pkg/mod.py",
                  start_line: 1,
                  end_line: 20,
                  text: "@router.get('/x')\ndef test_isolated():\n    pass\n",
                  truncated: false,
                });
              }
              if (url.includes("/graph?")) {
                return jsonResp({
                  center: rootNode,
                  members: [rootNode.id],
                  nodes: [rootNode, targetNode],
                  edges: [],
                  refs: [],
                });
              }
              if (url.includes("/tests-for?")) {
                return jsonResp({
                  root: rootNode,
                  depth: 6,
                  min_confidence: "low",
                  total: 0,
                  tests: [],
                  truncated: false,
                  limitations: ["Giới hạn pytest: chỉ xét tên hàm bắt đầu bằng test_"],
                });
              }
              if (url.includes("/file-neighbors?")) {
                return jsonResp({
                  file: fileNode,
                  min_confidence: "low",
                  outgoing: [],
                  incoming: [],
                });
              }
              if (url.includes("/trace?")) {
                return jsonResp({
                  source: rootNode,
                  target: targetNode,
                  depth: 8,
                  min_confidence: "low",
                  distance: null,
                  paths: [],
                  nodes: [],
                  edges: [],
                  truncated: false,
                });
              }
              if (url.includes("/architecture?")) {
                return jsonResp({
                  node_counts: { file: 2, function: 2 },
                  edge_counts: { CALLS: 0 },
                  tests_total: 1,
                  entries: { "router.get": 1 },
                  hotspots: [],
                  import_cycles: [],
                  import_cycles_total: 0,
                  min_confidence: "medium",
                });
              }
              if (url.includes("/dead-code?")) {
                return jsonResp({
                  total: 0,
                  candidates: [],
                  truncated: false,
                  limitations: ["Giới hạn dead-code: ứng viên để xem lại, không bắt được getattr"],
                });
              }
              if (url.includes("/repos/r1")) {
                return jsonResp({
                  id: "r1",
                  name: "mock-live-repo",
                  status: "ready",
                  error: null,
                  stats: {
                    python_files: 2,
                    parse_error_files: [],
                    nodes: { file: 2, function: 2 },
                    edges: { CALLS: 0 },
                    refs: 0,
                    call_edges_by_confidence: {},
                  },
                  scanned_at: "2026-11-17T05:00:00Z",
                  commit_sha: "1234567890abcdef",
                  pipeline_version: "1",
                  created_at: "2026-11-17T05:00:00Z",
                });
              }
              return jsonResp([]);
            };
            window.location.hash = "#/repo/r1?node=pkg%2Fmod.py%3A%3Atest_isolated&view=tests";
          });

          await page.click(page.byRole("button", /thu ket noi live api/i));
          await page.settle(300);

          const errAttr = await page.evaluate(() =>
            document.querySelector("[data-error-message]")?.getAttribute("data-error-message") || null,
          );
          assert.equal(errAttr, null, `Unexpected ErrorBoundary in T1-F16-02: ${errAttr}`);

          // Verify 7-char shortened commit_sha (1234567) + NodePanel "test" badge & "@router.get" entry_decorator
          const fullBody = normText(await page.getBodyText());
          assert.match(fullBody, /1234567/, "Expected shortened 7-char commit_sha in ExplorerPage");
          assert.match(fullBody, /@router\.get/, "Expected entry_decorator in NodePanel");

          // Verify TestsFor empty state + visible limitations
          const testsMain = normText(await getMainText(page));
          assert.match(testsMain, /khong tim thay bai test nao/);
          assert.match(testsMain, /gioi han pytest: chi xet ten ham bat dau bang test_/);

          // Switch to FileNeighbors -> verify empty outgoing & incoming states
          await page.click(page.byRole("tab", /phu thuoc file/i, { within: "main" }));
          await page.settle(150);
          const nbMain = normText(await getMainText(page));
          assert.match(nbMain, /khong phu thuoc vao file nao khac/);
          assert.match(nbMain, /khong co file nao trong repo phu thuoc vao file nay/);

          // Switch to Trace -> select quick target -> verify "Không có đường trong 8 bước"
          await page.click(page.byRole("tab", /^trace$/i, { within: "main" }));
          await page.settle(150);
          await page.click(page.byRole("button", /unreachable/i, { within: "main" }));
          await page.settle(150);
          const traceMain = normText(await getMainText(page));
          assert.match(traceMain, /khong co duong trong 8 buoc/);

          // Switch to Overview -> verify "ứng viên để xem lại" and visible dead-code limitations without clicking
          await page.click(page.byRole("tab", /tong quan repo/i, { within: "main" }));
          await page.settle(150);
          const ovMain = normText(await getMainText(page));
          assert.match(ovMain, /ung vien de xem lai/);
          assert.match(ovMain, /gioi han dead-code: ung vien de xem lai, khong bat duoc getattr/);
        });
      },
    },
    {
      id: "T1-F16-03",
      feature: "F16",
      name: "Core ExplorerPage displays backend HTTP 400 and HTTP 404 detail messages in ErrorBox alerts",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app?demo=1");
          await page.evaluate(() => {
            const fnNode = {
              id: "pkg/mod.py::fn",
              kind: "function",
              name: "fn",
              path: "pkg/mod.py",
              parent_id: "pkg/mod.py",
              qualname: "fn",
              line: 1,
              end_line: 5,
              has_error: false,
              has_children: false,
              decorators: [],
              entry_decorator: null,
              is_test: false,
            };
            window.fetch = async (input) => {
              const url = String(input);
              const jsonResp = (body, status = 200) =>
                new Response(JSON.stringify(body), {
                  status,
                  headers: { "content-type": "application/json" },
                });
              if (url.includes("/api/health")) return jsonResp({ status: "ok" });
              if (url.includes("/api/me")) {
                return jsonResp({
                  id: "u1",
                  email: "test@local",
                  role: "admin",
                  tenant_id: "t1",
                  auth: "test-account",
                });
              }
              if (url.includes("/repos/r1") && !url.includes("/file-neighbors") && !url.includes("/tests-for") && !url.includes("/node") && !url.includes("/tree") && !url.includes("/graph") && !url.includes("/code")) {
                return jsonResp({
                  id: "r1",
                  name: "mock-err-repo",
                  status: "ready",
                  error: null,
                  stats: {
                    python_files: 1,
                    parse_error_files: [],
                    nodes: { file: 1, function: 1 },
                    edges: {},
                    refs: 0,
                    call_edges_by_confidence: {},
                  },
                  scanned_at: "2026-11-17T05:00:00Z",
                  commit_sha: "abcdef1234567",
                  pipeline_version: "1",
                  created_at: "2026-11-17T05:00:00Z",
                });
              }
              if (url.includes("/tree")) return jsonResp([]);
              if (url.includes("/node?")) return jsonResp(fnNode);
              if (url.includes("/graph?")) {
                return jsonResp({ center: fnNode, members: [fnNode.id], nodes: [fnNode], edges: [], refs: [] });
              }
              if (url.includes("/code?")) {
                return jsonResp({ path: "pkg/mod.py", start_line: 1, end_line: 5, text: "def fn(): pass", truncated: false });
              }
              if (url.includes("/file-neighbors?")) {
                return jsonResp({ detail: "Chỉ tìm lân cận cho node loại file" }, 400);
              }
              if (url.includes("/tests-for?")) {
                return jsonResp({ detail: "Không tìm thấy node trong đồ thị hiện tại" }, 404);
              }
              return jsonResp([]);
            };
            window.location.hash = "#/repo/r1?node=pkg%2Fmod.py%3A%3Afn&view=neighbors";
          });

          await page.click(page.byRole("button", /thu ket noi live api/i));
          await page.settle(300);

          const errAttr = await page.evaluate(() =>
            document.querySelector("[data-error-message]")?.getAttribute("data-error-message") || null,
          );
          assert.equal(errAttr, null, `Unexpected ErrorBoundary in T1-F16-03: ${errAttr}`);

          // HTTP 400 detail on file-neighbors
          const main400 = normText(await getMainText(page));
          assert.match(main400, /chi tim lan can cho node loai file/);

          // HTTP 404 detail on tests-for
          await page.click(page.byRole("tab", /bai test/i, { within: "main" }));
          await page.settle(200);
          const main404 = normText(await getMainText(page));
          assert.match(main404, /khong tim thay node trong do thi hien tai/);
        });
      },
    },
    {
      id: "T1-F16-04",
      feature: "F16",
      name: "Non-core pages have zero horizontal scroll at 360px, 768px, and 1280px in both light and dark modes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          const routes = ["/", "/pricing", "/docs", "/security", "/changelog", "/contact", "/legal", "/login", "/register", "/forgot-password", "/profile", "/404"];
          const widths = [360, 768, 1280];
          for (const theme of ["dark", "light"]) {
            await page.evaluate((t) => {
              localStorage.setItem("ce.theme", t);
              document.documentElement.setAttribute("data-theme", t);
            }, theme);
            for (const w of widths) {
              await page.setViewport(w, 900);
              for (const r of routes) {
                await page.goto(r, { clear: true, settleMs: 80 });
                await page.assertNoHorizontalOverflow(`${r}@${w}px-${theme}`);
              }
            }
          }
        });
      },
    },
  ];
}
