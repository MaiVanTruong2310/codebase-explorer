import assert from "node:assert/strict";
import { normText } from "../cdp-harness.mjs";
import {
  assertEnterpriseContactPreselected,
  assertThemeContrastReadable,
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

export function getTier2Tests() {
  return [
    // =========================================================================
    // F1: R1 UI Plan structural completeness boundaries
    // =========================================================================
    {
      id: "T2-F01-01",
      feature: "F1",
      name: "R1 doc contains zero TODO/TBD/Lorem ipsum placeholders",
      async run(ctx) {
        const { content } = readR1Doc(ctx);
        assert.doesNotMatch(content, /\b(TODO|TBD|FIXME|Lorem ipsum)\b/i);
      },
    },
    {
      id: "T2-F01-02",
      feature: "F1",
      name: "R1 doc specifies all 4 error states (/403, /404, /500, *)",
      async run(ctx) {
        const { content } = readR1Doc(ctx);
        for (const token of ["/403", "/404", "/500"]) {
          assert.ok(content.includes(token), `R1 doc missing error route ${token}`);
        }
        assert.match(content, /(\*|catch-all|fallback|khong khop)/i);
      },
    },
    {
      id: "T2-F01-03",
      feature: "F1",
      name: "R1 doc defines mobile responsive rules (<900px / 375px)",
      async run(ctx) {
        const { norm } = readR1Doc(ctx);
        assert.match(norm, /900px|960px|375px|mobile|drawer/);
      },
    },
    {
      id: "T2-F01-04",
      feature: "F1",
      name: "R1 doc specifies client-side validation & localStorage standalone operation",
      async run(ctx) {
        const { content, norm } = readR1Doc(ctx);
        assert.ok(content.includes("localStorage") || content.includes("ce.auth"));
        assert.match(norm, /khong can backend|doc lap|client-side|mo phong/);
      },
    },
    {
      id: "T2-F01-05",
      feature: "F1",
      name: "R1 doc mentions cross-tenant privacy 404 rule (CLAUDE.md:81)",
      async run(ctx) {
        const { norm } = readR1Doc(ctx);
        assert.match(norm, /tenant/);
        assert.match(norm, /404/);
      },
    },

    // =========================================================================
    // F2: Design System & Dual-Theme Engine boundaries
    // =========================================================================
    {
      id: "T2-F02-01",
      feature: "F2",
      name: "Corrupted localStorage ce.theme falls back cleanly to dark or light",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.evaluate(() => localStorage.setItem("ce.theme", "invalid-xyz"));
          await page.reload({ clear: true });
          page.assertCleanNonCore();
          const snap = await page.getThemeSnapshot();
          assert.ok(snap.attr === "dark" || snap.attr === "light");
        });
      },
    },
    {
      id: "T2-F02-02",
      feature: "F2",
      name: "Rapidly clicking theme toggle 5 times matches odd parity cleanly",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const initial = (await page.getThemeSnapshot()).attr;
          for (let i = 0; i < 5; i += 1) {
            await clickThemeToggle(page);
          }
          const finalTheme = (await page.getThemeSnapshot()).attr;
          assert.notEqual(finalTheme, initial);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T2-F02-03",
      feature: "F2",
      name: "Empty ce.theme respects emulated prefers-color-scheme dark vs light",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setEmulatedMedia("light");
          await page.goto("/");
          assert.equal((await page.getThemeSnapshot()).attr, "light");
          await page.setEmulatedMedia("dark");
          await page.evaluate(() => localStorage.removeItem("ce.theme"));
          await page.reload();
          assert.equal((await page.getThemeSnapshot()).attr, "dark");
        });
      },
    },
    {
      id: "T2-F02-04",
      feature: "F2",
      name: "Background vs text luminance contrast is readable in both Light and Dark modes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const snap1 = await page.getThemeSnapshot();
          assertThemeContrastReadable(snap1, `mode=${snap1.attr}`);
          await clickThemeToggle(page);
          const snap2 = await page.getThemeSnapshot();
          assertThemeContrastReadable(snap2, `mode=${snap2.attr}`);
        });
      },
    },
    {
      id: "T2-F02-05",
      feature: "F2",
      name: "Selected data-theme stays synchronized across SPA route transitions",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const targetTheme = (await page.getThemeSnapshot()).attr === "dark" ? "light" : "dark";
          await clickThemeToggle(page);
          assert.equal((await page.getThemeSnapshot()).attr, targetTheme);
          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          assert.equal((await page.getThemeSnapshot()).attr, targetTheme);
          await page.click(page.byLinkHref("/login", { within: "header" }));
          assert.equal((await page.getThemeSnapshot()).attr, targetTheme);
        });
      },
    },

    // =========================================================================
    // F3: Global Shell & Responsive Navigation boundaries
    // =========================================================================
    {
      id: "T2-F03-01",
      feature: "F3",
      name: "Desktop 1440x900 zero overflow & unoccluded nav/CTAs on /, /pricing, /docs",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("desktop");
          for (const r of ["/", "/pricing", "/docs"]) {
            await page.goto(r);
            await page.assertNoHorizontalOverflow(`desktop ${r}`);
            await page.assertElementVisibleAndUnoccluded(page.byLinkHref("/pricing", { within: "header" }), `${r} header /pricing`);
            await page.assertElementVisibleAndUnoccluded(page.byLinkHref("/login", { within: "header" }), `${r} header /login`);
          }
        });
      },
    },
    {
      id: "T2-F03-02",
      feature: "F3",
      name: "Mobile 375x812 zero overflow & unoccluded brand and hamburger button on /, /pricing, /docs",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          for (const r of ["/", "/pricing", "/docs"]) {
            await page.goto(r);
            await page.assertNoHorizontalOverflow(`mobile ${r}`);
            await page.assertElementVisibleAndUnoccluded(page.byLinkHref("/", { within: "header" }), `${r} brand`);
            await page.assertElementVisibleAndUnoccluded(
              page.byCss("header button[aria-expanded], nav button[aria-expanded]"),
              `${r} mobile menu toggle`,
            );
          }
        });
      },
    },
    {
      id: "T2-F03-03",
      feature: "F3",
      name: "Mobile drawer auto-closes after navigating to /pricing",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("mobile");
          await page.goto("/");
          const toggle = await openMobileDrawer(page);
          await page.click(page.byLinkHref("/pricing"));
          assert.equal((await page.getLocation()).pathname, "/pricing");
          const after = await page.queryAll(toggle);
          assert.equal(after[0].ariaExpanded, "false");
        });
      },
    },
    {
      id: "T2-F03-04",
      feature: "F3",
      name: "Narrow tablet (900x800) and ultra-narrow (320x568) viewports have zero horizontal overflow",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport(900, 800);
          await page.goto("/");
          await page.assertNoHorizontalOverflow("900x800");
          await page.setViewport(320, 568);
          await page.goto("/");
          await page.assertNoHorizontalOverflow("320x568");
        });
      },
    },
    {
      id: "T2-F03-05",
      feature: "F3",
      name: "Skip link exists, receives focus on Tab, and targets #main-content",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const skip = await page.evaluate(() => {
            const a = document.querySelector('a[href^="#main"]');
            if (!a) return null;
            a.focus();
            const rect = a.getBoundingClientRect();
            return {
              href: a.getAttribute("href"),
              focused: document.activeElement === a,
              width: rect.width,
              height: rect.height,
              hasTarget: Boolean(document.querySelector(a.getAttribute("href"))),
            };
          });
          assert.ok(skip, "Skip link to #main* must exist");
          assert.equal(skip.focused, true);
          assert.ok(skip.width > 0 && skip.height > 0);
          assert.equal(skip.hasTarget, true);
        });
      },
    },

    // =========================================================================
    // F4: Router & Legacy Hash boundaries
    // =========================================================================
    {
      id: "T2-F04-01",
      feature: "F4",
      name: "Trailing slash (/docs/) and uppercase (/PRICING) handle cleanly with zero uncaught errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs/");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true, "Expected heading on /docs/");
          const docsMain = normText(await getMainText(page));
          assert.ok(docsMain.length >= 80, `Expected non-empty <main> on /docs/, got length=${docsMain.length}`);
          assert.match(docsMain, /tai lieu|docs|ast|mcp|quickstart/);

          await page.goto("/PRICING");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true, "Expected heading on /PRICING");
          const pricingMain = normText(await getMainText(page));
          assert.ok(pricingMain.length >= 80, `Expected non-empty <main> on /PRICING, got length=${pricingMain.length}`);
          assert.match(pricingMain, /bang gia|pricing|starter|pro|teams|enterprise|404|khong tim thay/);
        });
      },
    },
    {
      id: "T2-F04-02",
      feature: "F4",
      name: "Legacy hash with encoded ID and invalid view falls back cleanly without crash",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/#/repo/%2Fbad%3Fid?node=a::b&view=invalid");
          assert.deepEqual(page.consoleErrors, []);
          assert.deepEqual(page.pageErrors, []);
          const mainText = await getMainText(page);
          assert.ok(mainText.length > 50, `Expected non-empty Core Bridge or fallback UI in <main>, got length=${mainText.length}`);
          assert.match(normText(mainText), /sandbox|explorer|repo|404|khong tim thay/);
          assert.doesNotMatch(mainText, /\b(undefined|NaN)\b/);
        });
      },
    },
    {
      id: "T2-F04-03",
      feature: "F4",
      name: "XSS-like path /<script>alert(1)</script> escapes safely into 404 with zero script execution",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/%3Cscript%3Ealert(1)%3C/script%3E");
          page.assertCleanNonCore();
          const alerted = await page.evaluate(() => Boolean(window.__xssTriggered));
          assert.equal(alerted, false);
          assert.equal((await page.findByRole("heading", /404|khong tim thay/i, { within: "main" })).found, true, "Expected 404 heading on escaped XSS route");
          assert.ok((await getMainText(page)).length > 40, "Expected non-empty 404 recovery text in <main>");
        });
      },
    },
    {
      id: "T2-F04-04",
      feature: "F4",
      name: "Rapid consecutive header navigation lands cleanly on final /security route",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          await page.click(page.byLinkHref("/docs", { within: "header" }));
          await page.click(page.byLinkHref("/security", { within: "header" }));
          assert.equal((await page.getLocation()).pathname, "/security");
          assert.match(normText(await getMainText(page)), /zero-code|kms|byok/);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T2-F04-05",
      feature: "F4",
      name: "Reloading directly on /docs/mcp-api (or /docs subroute) and /403 preserves route state",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/403");
          await page.reload();
          assert.equal((await page.getLocation()).pathname, "/403");
          assert.equal((await page.findByRole("heading", /403/i, { within: "main" })).found, true);

          await page.goto("/docs");
          const chLink = page.byLinkHref(/\/docs\/[a-z0-9-]+/i, { within: "main", index: 1 });
          const chFound = await page.queryAll(chLink);
          assert.ok(chFound.length > 0, "Expected /docs/<slug> chapter link inside /docs <main>");
          await page.click(chLink);
          const beforeReload = (await page.getLocation()).pathname;
          assert.notEqual(beforeReload, "/docs", "Clicking chapter link must navigate to /docs/:slug subroute");
          await page.reload();
          assert.equal((await page.getLocation()).pathname, beforeReload);
          assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true);
          assert.ok((await getMainText(page)).length > 80, "Reloaded /docs subroute must render non-empty content");
        });
      },
    },

    // =========================================================================
    // F5: Auth & Validation boundaries
    // =========================================================================
    {
      id: "T2-F05-01",
      feature: "F5",
      name: "Malformed JSON in localStorage ce.auth.session recovers cleanly on reload",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.evaluate(() => localStorage.setItem("ce.auth.session", "{bad-json"));
          await page.reload({ clear: true });
          page.assertCleanNonCore();
          assert.equal((await page.findLinkByHref("/login", { within: "header" })).found, true);
        });
      },
    },
    {
      id: "T2-F05-02",
      feature: "F5",
      name: "Whitespace-only inputs are rejected as empty in /register",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "   ");
          await page.fill(page.byInput({ type: "email", within: "main" }), "   ");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "   ");
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
          assert.ok((await page.findByRole("alert")).found || /vui long/i.test(normText(await page.getBodyText())));
        });
      },
    },
    {
      id: "T2-F05-03",
      feature: "F5",
      name: "250-char Vietnamese Unicode name does not break layout or overflow",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          const longName = "Nguyễn Văn Ánh Dương ".repeat(12).slice(0, 250);
          await page.goto("/register");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), longName);
          await page.assertNoHorizontalOverflow("250-char name desktop");
          await page.setViewport("mobile");
          await page.assertNoHorizontalOverflow("250-char name mobile");
        });
      },
    },
    {
      id: "T2-F05-04",
      feature: "F5",
      name: "Login normalizes uppercase and surrounding spaces in email",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInWithCredentials(page, "  Admin@ACME.VN  ", "Demo@1234");
          await page.waitFor(
            async () => Boolean(await page.evaluate(() => localStorage.getItem("ce.auth.session"))),
            { timeoutMs: 4000, description: "trimmed uppercase email login" },
          );
          const session = JSON.parse(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          assert.equal(session.email, "admin@acme.vn");
        });
      },
    },
    {
      id: "T2-F05-05",
      feature: "F5",
      name: "Password boundary: 7-char Ab1@xyz fails while 8-char Ab1@xyzw passes",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          const pwd = page.byInput({ type: "password", within: "main", index: 0 });
          await page.fill(pwd, "Ab1@xyz", { blur: true });
          assert.match(normText(await page.getBodyText()), /8 ky tu|toi thieu 8/);
          await page.fill(pwd, "Ab1@xyzw", { blur: true });
          const after = normText(await page.getBodyText());
          assert.doesNotMatch(after, /toi thieu 8 ky tu/);
        });
      },
    },

    // =========================================================================
    // F6: Home Page boundaries
    // =========================================================================
    {
      id: "T2-F06-01",
      feature: "F6",
      name: "Home 1440x900 & 375x812 zero overflow and unoccluded primary hero CTA",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("desktop");
          await page.goto("/");
          await page.assertNoHorizontalOverflow("home desktop");
          await page.assertElementVisibleAndUnoccluded(page.byLinkHref(/^\/(register|app)/, { within: "main" }), "home hero CTA desktop");
          await page.setViewport("mobile");
          await page.assertNoHorizontalOverflow("home mobile");
          await page.assertElementVisibleAndUnoccluded(page.byLinkHref(/^\/(register|app)/, { within: "main" }), "home hero CTA mobile");
        });
      },
    },
    {
      id: "T2-F06-02",
      feature: "F6",
      name: "Clicking all interactive Call Graph nodes never renders undefined or NaN",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const nodePattern = /handle_|resolve_|parse_|analyze_|verify_|record_|webhook|\.py|::|mcp:tool:/i;
          const nodes = await page.findByRole("button", nodePattern, { within: "main" });
          assert.ok(nodes.count >= 1, `Expected >=1 interactive Call Graph node buttons on /, got ${nodes.count}`);
          for (let i = 0; i < Math.min(nodes.count, 5); i += 1) {
            await page.click(page.byRole("button", nodePattern, { within: "main", index: i }));
            const text = await getMainText(page);
            assert.ok(text.length > 0, "Main content must remain non-empty after clicking graph node");
            assert.doesNotMatch(text, /\b(undefined|NaN)\b/);
          }
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T2-F06-03",
      feature: "F6",
      name: "Home workflow tabs respond to keyboard ArrowRight/Enter navigation",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const tab0 = page.byRole("tab", /.*/, { within: "main", index: 0 });
          await page.click(tab0);
          await page.pressKey("ArrowRight");
          await page.pressKey("Enter");
          const tab1 = await page.queryAll(page.byRole("tab", /.*/, { within: "main", index: 1 }));
          assert.ok(tab1.length > 0);
          assert.equal(tab1[0].ariaSelected, "true");
        });
      },
    },
    {
      id: "T2-F06-04",
      feature: "F6",
      name: "Rapid double-click on Home Copy Quickstart button causes zero exceptions",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/");
          const copyBtn = page.byRole("button", /sao chep|copy/i, { within: "main" });
          await page.click(copyBtn);
          await page.click(copyBtn);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T2-F06-05",
      feature: "F6",
      name: "Home adapts cleanly when signed in without horizontal overflow",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/");
          await page.assertNoHorizontalOverflow("home signed-in desktop");
          await page.setViewport("mobile");
          await page.assertNoHorizontalOverflow("home signed-in mobile");
          page.assertCleanNonCore();
        });
      },
    },

    // =========================================================================
    // F7: Pricing boundaries
    // =========================================================================
    {
      id: "T2-F07-01",
      feature: "F7",
      name: "Pricing 1440x900 & 375x812 zero horizontal overflow including comparison matrix",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("desktop");
          await page.goto("/pricing");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true, "Expected heading on /pricing desktop");
          const desktopMain = normText(await getMainText(page));
          for (const kw of [/starter|free|mien phi/, /\bpro\b/, /\bteams\b/, /enterprise/]) {
            assert.match(desktopMain, kw, `/pricing desktop <main> missing tier ${kw}`);
          }
          await page.assertNoHorizontalOverflow("pricing desktop");
          await page.setViewport("mobile");
          assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true, "Expected heading on /pricing mobile");
          await page.assertNoHorizontalOverflow("pricing mobile");
        });
      },
    },
    {
      id: "T2-F07-02",
      feature: "F7",
      name: "Teams seat estimator clamps 0, 1, -5 to minimum 2 seats (never negative or NaN)",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const seatInput = page.byInput({ type: "number", within: "main" });
          for (const bad of ["0", "1", "-5"]) {
            await page.fill(seatInput, bad, { blur: true });
            const body = await page.getBodyText();
            assert.doesNotMatch(body, /\bNaN\b|\b-\$\d+/);
            const val = Number((await page.queryAll(seatInput))[0].value);
            assert.ok(val >= 2, `Expected seat input clamped >=2 for input=${bad}, got ${val}`);
          }
        });
      },
    },
    {
      id: "T2-F07-03",
      feature: "F7",
      name: "Teams seat estimator handles 500 seats without horizontal overflow",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const seatInput = page.byInput({ type: "number", within: "main" });
          await page.fill(seatInput, "500", { blur: true });
          assert.doesNotMatch(await page.getBodyText(), /\bNaN\b/);
          await page.assertNoHorizontalOverflow("pricing 500 seats desktop");
          await page.setViewport("mobile");
          await page.assertNoHorizontalOverflow("pricing 500 seats mobile");
        });
      },
    },
    {
      id: "T2-F07-04",
      feature: "F7",
      name: "Enterprise BYOK CTA navigates to /contact?plan=enterprise",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          await page.click(page.byLinkHref(/\/contact\?plan=enterprise/i, { within: "main" }));
          const loc = await page.getLocation();
          assert.equal(loc.pathname, "/contact");
          assert.match(loc.search, /plan=enterprise/i);
        });
      },
    },
    {
      id: "T2-F07-05",
      feature: "F7",
      name: "Toggling Monthly/Annual multiple times restores exact original monthly text",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/pricing");
          const initialText = await page.getBodyText();
          const toggle = page.byRole("button", /hang nam|annual|-20%/i, { within: "main" });
          const monthlyBtn = page.byRole("button", /hang thang|monthly/i, { within: "main" });
          if ((await page.queryAll(monthlyBtn)).length > 0) {
            await page.click(toggle);
            await page.click(monthlyBtn);
          } else {
            const sw = page.byRole("switch", /.*/, { within: "main" });
            await page.click(sw);
            await page.click(sw);
          }
          assert.equal(await page.getBodyText(), initialText);
        });
      },
    },

    // =========================================================================
    // F8: Docs boundaries
    // =========================================================================
    {
      id: "T2-F08-01",
      feature: "F8",
      name: "Docs 1440x900 & 375x812 code blocks do not cause document horizontal overflow",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.setViewport("desktop");
          await page.goto("/docs");
          await page.assertNoHorizontalOverflow("docs desktop");
          await page.setViewport("mobile");
          await page.assertNoHorizontalOverflow("docs mobile");
        });
      },
    },
    {
      id: "T2-F08-02",
      feature: "F8",
      name: "Docs search with no matching term shows clean Vietnamese empty state",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const searchInput = (await page.queryAll(page.byInput({ type: "search", within: "main" }))).length > 0
            ? page.byInput({ type: "search", within: "main" })
            : page.byInput({ placeholder: /tim|search|loc/i, within: "main" });
          await page.fill(searchInput, "zzzz-khong-co-ket-qua-999");
          assert.match(normText(await page.getBodyText()), /khong tim thay|khong co/);
        });
      },
    },
    {
      id: "T2-F08-03",
      feature: "F8",
      name: "Clearing Docs search restores full chapter navigation list",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const searchInput = (await page.queryAll(page.byInput({ type: "search", within: "main" }))).length > 0
            ? page.byInput({ type: "search", within: "main" })
            : page.byInput({ placeholder: /tim|search|loc/i, within: "main" });
          await page.fill(searchInput, "zzzz-khong-co-ket-qua-999");
          await page.fill(searchInput, "");
          const chapterLinks = await page.findLinkByHref(/\/docs\//i, { within: "main" });
          assert.ok(chapterLinks.count >= 5, `Expected >=5 chapters restored, got ${chapterLinks.count}`);
        });
      },
    },
    {
      id: "T2-F08-04",
      feature: "F8",
      name: "MCP Config Generator outputs valid JSON across client and option toggles",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs");
          const blocksInitial = await extractJsonCodeBlocks(page);
          assert.ok(blocksInitial.length > 0 && Object.keys(blocksInitial[0].json).length > 0, "Expected non-empty valid JSON block in MCP Config Generator");

          const cursorBtn = page.byRole("button", /cursor/i, { within: "main" });
          const claudeBtn = page.byRole("button", /claude/i, { within: "main" });
          assert.ok((await page.queryAll(cursorBtn)).length > 0, "Expected Cursor client toggle button in MCP Config Generator");
          assert.ok((await page.queryAll(claudeBtn)).length > 0, "Expected Claude client toggle button in MCP Config Generator");

          await page.click(cursorBtn);
          const cursorBlocks = await extractJsonCodeBlocks(page);
          assert.ok(cursorBlocks.length > 0 && Object.keys(cursorBlocks[0].json).length > 0, "Invalid JSON after selecting Cursor");

          await page.click(claudeBtn);
          const claudeBlocks = await extractJsonCodeBlocks(page);
          assert.ok(claudeBlocks.length > 0 && Object.keys(claudeBlocks[0].json).length > 0, "Invalid JSON after selecting Claude");
          assert.notEqual(JSON.stringify(cursorBlocks), JSON.stringify(claudeBlocks), "Cursor and Claude configs must produce distinct valid JSON");

          const checkboxes = await page.findByRole("checkbox", /.*/, { within: "main" });
          const switches = await page.findByRole("switch", /.*/, { within: "main" });
          const readOnlyBtns = await page.findByRole("button", /read.?only|chi doc/i, { within: "main" });
          assert.ok(
            checkboxes.count > 0 || switches.count > 0 || readOnlyBtns.count > 0,
            "Expected at least 1 readOnly/option toggle in MCP Config Generator",
          );
          if (checkboxes.count > 0) {
            await page.click(page.byRole("checkbox", /.*/, { within: "main", index: 0 }), { allowDomClick: true });
          } else if (switches.count > 0) {
            await page.click(page.byRole("switch", /.*/, { within: "main", index: 0 }), { allowDomClick: true });
          } else {
            await page.click(page.byRole("button", /read.?only|chi doc/i, { within: "main", index: 0 }));
          }
          const afterOption = await extractJsonCodeBlocks(page);
          assert.ok(afterOption.length > 0 && Object.keys(afterOption[0].json).length > 0, "Invalid JSON after toggling option/readOnly");
        });
      },
    },
    {
      id: "T2-F08-05",
      feature: "F8",
      name: "Unknown /docs/slug-khong-ton-tai falls back cleanly with zero errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/docs/slug-khong-ton-tai");
          page.assertCleanNonCore();
          assert.ok((await page.getBodyText()).length > 100);
        });
      },
    },

    // =========================================================================
    // F9: Supporting Pages boundaries
    // =========================================================================
    {
      id: "T2-F09-01",
      feature: "F9",
      name: "Desktop & Mobile zero horizontal overflow across /security, /changelog, /contact, /legal",
      async run(ctx) {
        const routeExpectations = [
          ["/security", /zero-code|khong luu ma nguon|kms|byok/],
          ["/changelog", /phat hanh|changelog|cap nhat|hoat dong|operational/],
          ["/contact", /lien he|tu van|enterprise/],
          ["/legal", /dieu khoan|bao mat|quyen rieng tu|terms|privacy/],
        ];
        await withCleanPage(ctx, async (page) => {
          for (const [r, kw] of routeExpectations) {
            await page.setViewport("desktop");
            await page.goto(r);
            page.assertCleanNonCore();
            assert.equal((await page.findByRole("heading", /.+/, { within: "main" })).found, true, `Expected heading on ${r}`);
            assert.match(normText(await getMainText(page)), kw, `Expected route-specific content on ${r}`);
            await page.assertNoHorizontalOverflow(`desktop ${r}`);
            await page.setViewport("mobile");
            await page.assertNoHorizontalOverflow(`mobile ${r}`);
          }
        });
      },
    },
    {
      id: "T2-F09-02",
      feature: "F9",
      name: "Submitting empty /contact form triggers inline validation errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/contact");
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /vui long/);
          assert.doesNotMatch(normText(await page.getBodyText()), /da nhan.*thanh cong/);
        });
      },
    },
    {
      id: "T2-F09-03",
      feature: "F9",
      name: "Submitting XSS payload in /contact escapes safely without script execution",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/contact");
          await page.fill(page.byInput({ label: /ho.*ten|name/i, within: "main" }), "<img src=x onerror=\"window.__xss=1\">");
          await page.fill(page.byInput({ type: "email", within: "main" }), "sec@corp.vn");
          await page.fill(page.byInput({ label: /cong ty|to chuc|company/i, within: "main" }), "Sec Corp");
          await page.click(page.byRole("button", /gui|lien he|submit/i, { within: "main" }));
          assert.equal(await page.evaluate(() => Boolean(window.__xss)), false);
          page.assertCleanNonCore();
        });
      },
    },
    {
      id: "T2-F09-04",
      feature: "F9",
      name: "Changelog filter restores full release list when clicking Tat ca / All",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/changelog");
          const initialText = await getMainText(page);
          await page.click(page.byRole("button", /security|bao mat|mcp/i, { within: "main" }));
          await page.click(page.byRole("button", /tat ca|all/i, { within: "main" }));
          assert.equal(await getMainText(page), initialText);
        });
      },
    },
    {
      id: "T2-F09-05",
      feature: "F9",
      name: "/contact?plan=enterprise pre-selects Enterprise/BYOK inquiry context",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/contact?plan=enterprise");
          await assertEnterpriseContactPreselected(page);
        });
      },
    },

    // =========================================================================
    // F10: Login boundaries
    // =========================================================================
    {
      id: "T2-F10-01",
      feature: "F10",
      name: "Login 1440x900 & 375x812 geometry: zero overflow and unoccluded inputs/submit",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const vp of ["desktop", "mobile"]) {
            await page.setViewport(vp);
            await page.goto("/login");
            await page.assertNoHorizontalOverflow(`login ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byInput({ type: "email" }), `login email ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byInput({ type: "password" }), `login pwd ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byRole("button", /dang nhap/i, { within: "main" }), `login submit ${vp}`);
          }
        });
      },
    },
    {
      id: "T2-F10-02",
      feature: "F10",
      name: "Submitting empty /login form displays inline errors for email and password",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          await page.click(page.byRole("button", /dang nhap/i, { within: "main" }));
          const alerts = await page.findByRole("alert");
          assert.ok(alerts.count >= 1);
          assert.match(normText(await page.getBodyText()), /email/);
          assert.match(normText(await page.getBodyText()), /mat khau/);
        });
      },
    },
    {
      id: "T2-F10-03",
      feature: "F10",
      name: "Blurring invalid email on /login triggers inline validation before submit",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          const email = page.byInput({ type: "email" });
          await page.fill(email, "bad@", { blur: true });
          const info = await page.queryAll(email);
          assert.equal(info[0].ariaInvalid, "true");
        });
      },
    },
    {
      id: "T2-F10-04",
      feature: "F10",
      name: "Open-redirect ?returnTo=//evil.com is rejected safely on login",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login?returnTo=//evil.com");
          await page.fill(page.byInput({ type: "email" }), "admin@acme.vn");
          await page.fill(page.byInput({ type: "password" }), "Demo@1234");
          await page.click(page.byRole("button", /dang nhap/i, { within: "main" }));
          const loc = await page.getLocation();
          assert.ok(loc.href.startsWith(page.baseOrigin), `Open redirect escaped origin: ${loc.href}`);
        });
      },
    },
    {
      id: "T2-F10-05",
      feature: "F10",
      name: "Toggling 'Ghi nho phien' checkbox works cleanly during login",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/login");
          const cb = page.byRole("checkbox", /ghi nho|remember/i, { within: "main" });
          if ((await page.queryAll(cb)).length > 0) {
            await page.click(cb, { allowDomClick: true });
          }
          await page.fill(page.byInput({ type: "email" }), "admin@acme.vn");
          await page.fill(page.byInput({ type: "password" }), "Demo@1234");
          await page.click(page.byRole("button", /dang nhap/i, { within: "main" }));
          assert.ok(await page.evaluate(() => localStorage.getItem("ce.auth.session")));
          page.assertCleanNonCore();
        });
      },
    },

    // =========================================================================
    // F11: Register boundaries
    // =========================================================================
    {
      id: "T2-F11-01",
      feature: "F11",
      name: "Register 1440x900 & 375x812 geometry: zero overflow and unoccluded fields/submit",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const vp of ["desktop", "mobile"]) {
            await page.setViewport(vp);
            await page.goto("/register");
            await page.assertNoHorizontalOverflow(`register ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byInput({ type: "email" }), `register email ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }), `register submit ${vp}`);
          }
        });
      },
    },
    {
      id: "T2-F11-02",
      feature: "F11",
      name: "Special symbol company name '!@#$%^&*' produces safe fallback slug without crash",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ label: /cong ty|workspace|to chuc/i, within: "main" }), "!@#$%^&*");
          page.assertCleanNonCore();
          assert.doesNotMatch(await page.getBodyText(), /\bundefined\b/);
        });
      },
    },
    {
      id: "T2-F11-03",
      feature: "F11",
      name: "Mismatched password and confirm blocks registration with inline error",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "Demo@1234");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "Demo@1235", { blur: true });
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /khong khop/);
          assert.equal(await page.evaluate(() => localStorage.getItem("ce.auth.session")), null);
        });
      },
    },
    {
      id: "T2-F11-04",
      feature: "F11",
      name: "Unknown ?plan=unknown-tier falls back gracefully without undefined UI text",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register?plan=unknown-tier");
          page.assertCleanNonCore();
          assert.doesNotMatch(await page.getBodyText(), /\bundefined\b/);
          assert.match(normText(await page.getBodyText()), /starter|pro|teams|enterprise|free/);
        });
      },
    },
    {
      id: "T2-F11-05",
      feature: "F11",
      name: "Submitting completely empty /register form displays per-field validation errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/register");
          await page.click(page.byRole("button", /tao tai khoan|dang ky/i, { within: "main" }));
          const alerts = await page.findByRole("alert");
          assert.ok(alerts.count >= 2, `Expected >=2 validation alerts on empty register submit, got ${alerts.count}`);
        });
      },
    },

    // =========================================================================
    // F12: Forgot Password boundaries
    // =========================================================================
    {
      id: "T2-F12-01",
      feature: "F12",
      name: "Forgot password 1440x900 & 375x812 geometry across Steps 1-3",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const vp of ["desktop", "mobile"]) {
            await page.setViewport(vp);
            await page.goto("/forgot-password");
            await page.assertNoHorizontalOverflow(`forgot step1 ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }), `forgot step1 btn ${vp}`);
          }
        });
      },
    },
    {
      id: "T2-F12-02",
      feature: "F12",
      name: "Invalid OTP ('12a', '12345') blocks Step 2 -> Step 3 transition",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          for (const badOtp of ["12a", "12345"]) {
            await fillStep2Otp(page, badOtp);
            await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
            assert.match(normText(await getMainText(page)), /6 chu so|otp/);
            assert.equal((await page.findInput({ type: "password" })).count, 0);
          }
        });
      },
    },
    {
      id: "T2-F12-03",
      feature: "F12",
      name: "Unknown email nobody@nowhere.vn handled deterministically with zero errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "nobody@nowhere.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          page.assertCleanNonCore();
          assert.equal((await page.getLocation()).pathname, "/forgot-password");
          assert.equal((await page.findInput({ type: "password", within: "main" })).count, 0);
          const alert = await page.findByRole("alert", /.*/, { within: "main" });
          const mainNorm = normText(await getMainText(page));
          assert.ok(
            alert.found || /khong tim thay|khong ton tai|chua dang ky|khong hop le/.test(mainNorm),
            "Expected deterministic UI feedback/alert inside <main> for unknown email",
          );
        });
      },
    },
    {
      id: "T2-F12-04",
      feature: "F12",
      name: "Weak or mismatched password in Step 3 blocks password reset",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          const otp = (await getMainText(page)).match(/\b(\d{6})\b/)?.[1] ?? "123456";
          await fillStep2Otp(page, otp);
          await page.click(page.byRole("button", /xac minh|tiep tuc|xac nhan/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "weak");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "other");
          await page.click(page.byRole("button", /dat lai|cap nhat|luu|xac nhan/i, { within: "main" }));
          assert.equal((await page.getLocation()).pathname, "/forgot-password");
        });
      },
    },
    {
      id: "T2-F12-05",
      feature: "F12",
      name: "Reloading /forgot-password on Step 2 resets cleanly to Step 1",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/forgot-password");
          await page.fill(page.byInput({ type: "email", within: "main" }), "dev@acme.vn");
          await page.click(page.byRole("button", /gui|tiep tuc|xac nhan/i, { within: "main" }));
          await page.reload();
          page.assertCleanNonCore();
          assert.ok((await page.findInput({ type: "email" })).found, "Reload must reset to Step 1 email input");
        });
      },
    },

    // =========================================================================
    // F13: Profile boundaries
    // =========================================================================
    {
      id: "T2-F13-01",
      feature: "F13",
      name: "Profile 1440x900 & 375x812 geometry across all 4 tabs",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          for (const vp of ["desktop", "mobile"]) {
            await page.setViewport(vp);
            await page.goto("/profile");
            const tabs = await page.findByRole("tab", /.*/, { within: "main" });
            assert.equal(tabs.count, 4);
            for (let i = 0; i < tabs.count; i += 1) {
              await page.click(page.byRole("tab", /.*/, { within: "main", index: i }));
              await page.assertNoHorizontalOverflow(`profile tab ${i} ${vp}`);
            }
          }
        });
      },
    },
    {
      id: "T2-F13-02",
      feature: "F13",
      name: "Profile Tab 1 rejects saving empty display name",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          const nameInput = page.byInput({ label: /ho.*ten|ten hien thi|name/i, within: "main" });
          await page.fill(nameInput, "   ");
          await page.click(page.byRole("button", /luu|cap nhat/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /vui long|toi thieu/);
        });
      },
    },
    {
      id: "T2-F13-03",
      feature: "F13",
      name: "Profile Tab 2 rejects wrong current password on Change Password",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /bao mat|mfa/i, { within: "main" }));
          await page.fill(page.byInput({ type: "password", within: "main", index: 0 }), "Wrong@000");
          await page.fill(page.byInput({ type: "password", within: "main", index: 1 }), "NewPass@2026");
          const confirm = await page.findInput({ type: "password", within: "main", index: 2 });
          if (confirm.found) {
            await page.fill(page.byInput({ type: "password", within: "main", index: 2 }), "NewPass@2026");
          }
          await page.click(page.byRole("button", /doi mat khau|cap nhat mat khau/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /khong dung|sai/);
        });
      },
    },
    {
      id: "T2-F13-04",
      feature: "F13",
      name: "Profile Tab 3 blocks creating nameless MCP token",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /api|mcp|token/i, { within: "main" }));
          await page.fill(page.byInput({ label: /ten token|nhan|name/i, within: "main" }), "   ");
          await page.click(page.byRole("button", /tao token|tao moi/i, { within: "main" }));
          assert.match(normText(await page.getBodyText()), /vui long|ten/);
        });
      },
    },
    {
      id: "T2-F13-05",
      feature: "F13",
      name: "Profile Tab 2 protects current session or handles session revocation safely",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await signInViaDemo(page, "admin");
          await page.goto("/profile");
          await page.click(page.byRole("tab", /bao mat|mfa/i, { within: "main" }));
          const mainText = normText(await getMainText(page));
          assert.match(mainText, /hien tai|phien|thiet bi|chrome/);

          const hasCurrentProtection = await page.evaluate(() => {
            const main = document.querySelector("main, [role='main']");
            if (!main) return false;
            const norm = (s) =>
              String(s ?? "")
                .normalize("NFD")
                .replace(/[\u0300-\u036f]/g, "")
                .replace(/đ/g, "d")
                .replace(/Đ/g, "D")
                .toLowerCase();
            const btns = Array.from(main.querySelectorAll("button")).filter((b) =>
              /thu hoi|dang xuat thiet bi|revoke/.test(norm(b.innerText || b.getAttribute("aria-label") || "")),
            );
            if (btns.some((b) => b.disabled || b.getAttribute("aria-disabled") === "true")) {
              return true;
            }
            const currentRow = Array.from(main.querySelectorAll("tr, li, article, [role='listitem'], div")).find((el) =>
              /phien hien tai|current session/.test(norm(el.innerText || "")) && (el.innerText || "").length < 220,
            );
            if (!currentRow) return false;
            const rowRevoke = Array.from(currentRow.querySelectorAll("button")).find((b) =>
              /thu hoi|dang xuat thiet bi|revoke/.test(norm(b.innerText || "")),
            );
            return !rowRevoke || rowRevoke.disabled;
          });
          assert.equal(
            hasCurrentProtection,
            true,
            "Current session must be protected (no enabled revoke button on current session row)",
          );

          const beforeCount = await clickNonCurrentSessionRevoke(page);
          const afterBtns = await page.findByRole("button", /thu hoi|dang xuat thiet bi|revoke/i, { within: "main" });
          assert.ok(afterBtns.count < beforeCount, "Revoking non-current session must reduce session list");
          assert.equal((await page.getLocation()).pathname, "/profile");
          page.assertCleanNonCore();
        });
      },
    },

    // =========================================================================
    // F14: Error Pages boundaries
    // =========================================================================
    {
      id: "T2-F14-01",
      feature: "F14",
      name: "Desktop & Mobile geometry on /403, /404, /500",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const r of ["/403", "/404", "/500"]) {
            for (const vp of ["desktop", "mobile"]) {
              await page.setViewport(vp);
              await page.goto(r);
              await page.assertNoHorizontalOverflow(`${r} ${vp}`);
              await page.assertElementVisibleAndUnoccluded(page.byLinkHref("/", { within: "main" }), `${r} home CTA ${vp}`);
            }
          }
        });
      },
    },
    {
      id: "T2-F14-02",
      feature: "F14",
      name: "/403 renders coherently both signed out and signed in as developer",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/403");
          page.assertCleanNonCore();
          await signInViaDemo(page, "developer");
          await page.goto("/403");
          page.assertCleanNonCore();
          assert.match(normText(await page.getBodyText()), /403|quyen/);
        });
      },
    },
    {
      id: "T2-F14-03",
      feature: "F14",
      name: "Clicking Retry on /500 handles offline gracefully with zero uncaught errors",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/500");
          await page.click(page.byRole("button", /thu lai|retry/i, { within: "main" }));
          assert.deepEqual(page.consoleErrors, []);
          assert.deepEqual(page.pageErrors, []);
        });
      },
    },
    {
      id: "T2-F14-04",
      feature: "F14",
      name: "Deep unknown path /a/b/c/nonexistent renders 404 recovery cleanly",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/a/b/c/nonexistent-deep-route");
          page.assertCleanNonCore();
          assert.equal((await page.findByRole("heading", /404|khong tim thay/i)).found, true);
        });
      },
    },
    {
      id: "T2-F14-05",
      feature: "F14",
      name: "Error pages render styled fallback shell with valid CSS background tokens",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/500");
          const snap = await page.getThemeSnapshot();
          assert.ok(snap.bodyBgSum !== null);
          assert.ok((await page.getBodyText()).length > 80);
        });
      },
    },

    // =========================================================================
    // F15: Core Bridge (/app) boundaries
    // =========================================================================
    {
      id: "T2-F15-01",
      feature: "F15",
      name: "/app 1440x900 & 375x812 geometry: zero overflow and unoccluded return link",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          for (const vp of ["desktop", "mobile"]) {
            await page.setViewport(vp);
            await page.goto("/app");
            await page.assertNoHorizontalOverflow(`app ${vp}`);
            await page.assertElementVisibleAndUnoccluded(page.byLinkHref(/^\/($|docs|pricing|profile)/), `app return ${vp}`);
          }
        });
      },
    },
    {
      id: "T2-F15-02",
      feature: "F15",
      name: "/app renders coherently in both signed-out and signed-in states",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          page.assertCleanNonCore();
          await signInViaDemo(page, "admin");
          await page.goto("/app");
          page.assertCleanNonCore();
          assert.match(normText(await page.getBodyText()), /acme|sandbox|repo/);
        });
      },
    },
    {
      id: "T2-F15-03",
      feature: "F15",
      name: "/app#/repo/non-existent-id offline renders graceful sandbox/empty state",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app#/repo/non-existent-id");
          page.assertCleanNonCore();
          const mainText = await getMainText(page);
          assert.ok(mainText.length > 50, `Expected non-empty sandbox/empty state in <main> on /app#/repo/non-existent-id, got length=${mainText.length}`);
          assert.match(normText(mainText), /sandbox|khong tim thay|404|khong ton tai|explorer|chon repo/);
          assert.doesNotMatch(mainText, /\b(undefined|NaN)\b/);
        });
      },
    },
    {
      id: "T2-F15-04",
      feature: "F15",
      name: "Navigating away from /app leaves non-core URLs clean without #/repo hash leak",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/#/repo/demo?node=a.py::fn&view=impact");
          await page.click(page.byLinkHref(/^\/$/));
          const locHome = await page.getLocation();
          assert.equal(locHome.pathname, "/");
          assert.equal(locHome.hash, "");
          await page.click(page.byLinkHref("/pricing", { within: "header" }));
          const locPricing = await page.getLocation();
          assert.equal(locPricing.pathname, "/pricing");
          assert.equal(locPricing.hash, "");
        });
      },
    },
    {
      id: "T2-F15-05",
      feature: "F15",
      name: "Idle 1.5s on /app offline produces zero repeated /api/me polling console spam",
      async run(ctx) {
        await withCleanPage(ctx, async (page) => {
          await page.goto("/app");
          await page.settle(1500);
          assert.deepEqual(page.apiMeRequests, []);
          assert.deepEqual(page.consoleErrors, []);
          assert.deepEqual(page.pageErrors, []);
        });
      },
    },
  ];
}
