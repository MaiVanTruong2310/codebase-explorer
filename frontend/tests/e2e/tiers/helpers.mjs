import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { normText, parseCssRgbSum } from "../cdp-harness.mjs";

export const ALL_CORE_AND_NONCORE_ROUTES = [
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

export const NON_CORE_ROUTES = ALL_CORE_AND_NONCORE_ROUTES.filter((r) => r !== "/app");

/** Khởi tạo trang sạch sẽ (xóa localStorage/sessionStorage trên origin) cho từng test case độc lập. */
export async function withCleanPage(ctx, fn) {
  const page = await ctx.newPage();
  try {
    await page.setViewport("desktop");
    await page.goto("/");
    await page.evaluate(() => {
      localStorage.clear();
      sessionStorage.clear();
    });
    await fn(page);
  } finally {
    await page.close();
  }
}

/** Đọc nội dung tài liệu R1 `docs/design/ui-non-core-plan.md`. */
export function readR1Doc(ctx) {
  const docPath = path.join(ctx.repoRoot, "docs", "design", "ui-non-core-plan.md");
  assert.ok(fs.existsSync(docPath), `R1 plan document missing: ${docPath}`);
  const content = fs.readFileSync(docPath, "utf8");
  return { docPath, content, norm: normText(content) };
}

/** Tìm và click nút chuyển theme sáng/tối dựa trên ngữ nghĩa ARIA/text. */
export async function clickThemeToggle(page) {
  const candidates = [
    page.byRole("button", /giao dien|theme|sang|toi|dark|light|che do/i),
    page.byCss("header button[aria-label]", { text: /giao dien|theme|sang|toi|dark|light/i }),
  ];
  for (const loc of candidates) {
    const found = await page.queryAll(loc);
    if (found.length > 0) {
      await page.click(loc);
      return;
    }
  }
  assert.fail("Theme toggle button not found in header/page");
}

/** Đọc nội dung văn bản trong vùng chính (<main> / [role='main']), tránh lọt chữ từ SiteFooter. */
export async function getMainText(page) {
  return page.evaluate(() => {
    const main = document.querySelector("main, [role='main']");
    return main ? (main.innerText || "").trim() : "";
  });
}

/** Kiểm tra header sau đăng nhập: có /app và mở dropdown menu người dùng để thấy /profile. */
export async function assertAuthenticatedHeaderProfile(page) {
  const appLink = await page.findLinkByHref("/app", { within: "header" });
  assert.ok(appLink.found, "Authenticated header must link to /app");

  const directProfile = await page.findLinkByHref("/profile", { within: "header" });
  if (directProfile.found) {
    return;
  }

  const menuTrigger = page.byCss('header button[aria-haspopup="menu"]');
  const triggers = await page.queryAll(menuTrigger);
  assert.ok(
    triggers.length > 0,
    "Authenticated header must expose /profile link or user menu trigger button[aria-haspopup='menu']",
  );
  if (triggers[0].ariaExpanded !== "true") {
    await page.click(menuTrigger);
  }
  const afterOpen = await page.queryAll(menuTrigger);
  assert.equal(afterOpen[0]?.ariaExpanded, "true", "User menu trigger must set aria-expanded='true'");
  const menuProfile = await page.findLinkByHref("/profile", { within: "header" });
  assert.ok(menuProfile.found, "Opening header user menu must reveal /profile link");
}

/** Điền mã OTP ở Bước 2 (/forgot-password) bằng bộ định vị ưu tiên label/placeholder thay vì input đầu tiên. */
export async function fillStep2Otp(page, otp) {
  const candidates = [
    page.byInput({ label: /otp|ma xac thuc|ma xac nhan|6 chu so/i, within: "main" }),
    page.byInput({ placeholder: /otp|246810|123456|6 chu so/i, within: "main" }),
    page.byInput({ type: "text", within: "main" }),
    page.byInput({ within: "main" }),
  ];
  for (const loc of candidates) {
    if ((await page.queryAll(loc)).length > 0) {
      await page.fill(loc, otp);
      return;
    }
  }
  assert.fail("Step 2 OTP input not found inside <main>");
}

/** Nhấn thu hồi một phiên phụ (không phải phiên hiện tại) trên /profile Tab 2 và xác nhận session vẫn còn. */
export async function clickNonCurrentSessionRevoke(page) {
  const revokeLoc = page.byRole("button", /thu hoi|dang xuat thiet bi|revoke/i, { within: "main" });
  const btns = await page.queryAll(revokeLoc);
  assert.ok(btns.length > 0, "Expected at least 1 session revoke button inside /profile Tab 2 <main>");

  const targetIdx = await page.evaluate(() => {
    const main = document.querySelector("main, [role='main']");
    if (!main) return -1;
    const norm = (s) =>
      String(s ?? "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/đ/g, "d")
        .replace(/Đ/g, "D")
        .replace(/\s+/g, " ")
        .trim()
        .toLowerCase();
    const candidates = Array.from(main.querySelectorAll('button, [role="button"]')).filter((el) => {
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") return false;
      const label = norm(el.getAttribute("aria-label") || el.innerText || el.textContent || "");
      return /thu hoi|dang xuat thiet bi|revoke/.test(label);
    });
    const enabled = [];
    for (let i = 0; i < candidates.length; i += 1) {
      const el = candidates[i];
      if (el.disabled || el.getAttribute("aria-disabled") === "true") continue;
      const row = el.closest("tr, li, article, [role='listitem']") || el.parentElement;
      const rowText = norm(row?.innerText || "");
      enabled.push({ index: i, isCurrentRow: /phien hien tai|current session/.test(rowText) });
    }
    const nonCurrent = enabled.find((e) => !e.isCurrentRow);
    if (nonCurrent) return nonCurrent.index;
    return enabled.length > 0 ? enabled[enabled.length - 1].index : -1;
  });

  assert.ok(targetIdx >= 0, "Expected an enabled revoke button for a non-current session in /profile Tab 2");
  await page.click(
    page.byRole("button", /thu hoi|dang xuat thiet bi|revoke/i, { within: "main", index: targetIdx }),
  );
  assert.ok(
    await page.evaluate(() => Boolean(localStorage.getItem("ce.auth.session"))),
    "Revoking a non-current session must NOT clear active ce.auth.session",
  );
  return btns.length;
}

/** Xác minh /contact?plan=enterprise thực sự pre-select ngữ cảnh Enterprise/BYOK trong <main>. */
export async function assertEnterpriseContactPreselected(page) {
  const mainNorm = normText(await getMainText(page));
  assert.match(mainNorm, /enterprise|byok|kms/, "Expected Enterprise/BYOK context inside /contact <main>");

  const check = await page.evaluate(() => {
    const main = document.querySelector("main, [role='main']");
    if (!main) return { ok: false, reason: "missing <main>" };
    const selects = Array.from(main.querySelectorAll("select"));
    const entSelects = selects.filter((sel) =>
      Array.from(sel.options).some((o) => /enterprise|byok/i.test(`${o.value} ${o.textContent}`)),
    );
    if (entSelects.length > 0) {
      const matched = entSelects.some((sel) =>
        /enterprise|byok/i.test(`${sel.value} ${sel.selectedOptions?.[0]?.textContent || ""}`),
      );
      return {
        ok: matched,
        reason: matched ? "select matched" : `select value="${entSelects[0].value}" is not enterprise`,
      };
    }
    const checkedRadio = Array.from(main.querySelectorAll('input[type="radio"]:checked')).some((r) =>
      /enterprise|byok/i.test(`${r.value} ${r.closest("label")?.textContent || ""}`),
    );
    if (checkedRadio) return { ok: true, reason: "radio matched" };
    const badgeOrInput = Array.from(
      main.querySelectorAll('input, [role="status"], [aria-selected="true"], [aria-pressed="true"]'),
    ).some((el) => /enterprise|byok/i.test(`${el.value || ""} ${el.textContent || ""}`));
    return {
      ok: badgeOrInput,
      reason: badgeOrInput ? "control/badge matched" : "no pre-selected enterprise option/control found in <main>",
    };
  });
  assert.equal(check.ok, true, `/contact?plan=enterprise pre-selection failed: ${check.reason}`);
}

/** Đăng nhập nhanh bằng nút Demo Quick Login hoặc qua form /login nếu cần. */
export async function signInViaDemo(page, role = "admin") {
  await page.goto("/login");
  const pattern = role === "admin" ? /admin|quan tri/i : /developer|lap trinh|dev/i;
  const btn = page.byRole("button", pattern, { within: "main" });
  const found = await page.queryAll(btn);
  assert.ok(found.length > 0, `Demo Quick Login button not found for role=${role}`);
  await page.click(btn);
  await page.waitFor(
    async () => {
      const raw = await page.evaluate(() => localStorage.getItem("ce.auth.session"));
      return Boolean(raw);
    },
    { timeoutMs: 4000, description: `session populated after demo login (${role})` },
  );
}

/** Đăng nhập qua form chuẩn trên /login với email + mật khẩu. */
export async function signInWithCredentials(page, email, password) {
  await page.goto("/login");
  await page.fill(page.byInput({ type: "email" }), email);
  await page.fill(page.byInput({ type: "password" }), password);
  await page.click(page.byRole("button", /dang nhap/i));
}

/** Lấy tất cả block JSON hợp lệ trong <pre>/<code> trên trang hiện tại. */
export async function extractJsonCodeBlocks(page) {
  return page.evaluate(() => {
    const blocks = Array.from(document.querySelectorAll("pre, code"));
    const parsed = [];
    for (const el of blocks) {
      const text = (el.textContent || "").trim();
      if (text.startsWith("{") && text.endsWith("}")) {
        try {
          parsed.push({ raw: text, json: JSON.parse(text) });
        } catch {
          // ignore non-json
        }
      }
    }
    return parsed;
  });
}

/** Kiểm tra độ tương phản cơ bản giữa màu nền và màu chữ body. */
export function assertThemeContrastReadable(snap, label = "") {
  const bgSum = snap.bodyBgSum ?? parseCssRgbSum(snap.bodyBg);
  const fgSum = snap.bodyColorSum ?? parseCssRgbSum(snap.bodyColor);
  assert.ok(bgSum !== null && fgSum !== null, `Invalid RGB colors (${label}): ${JSON.stringify(snap)}`);
  const diff = Math.abs(bgSum - fgSum);
  assert.ok(
    diff >= 300,
    `Insufficient contrast between body background (${snap.bodyBg}) and text (${snap.bodyColor}) in ${label}`,
  );
}

/** Mở mobile drawer ở viewport 375x812 và trả về locator của nút toggle. */
export async function openMobileDrawer(page) {
  const toggleBtn = page.byCss('header button[aria-expanded], nav button[aria-expanded]');
  const items = await page.queryAll(toggleBtn);
  if (items.length > 0) {
    if (items[0].ariaExpanded !== "true") {
      await page.click(toggleBtn);
    }
    return toggleBtn;
  }
  const fallback = page.byRole("button", /menu|dieu huong|mo rong/i);
  const fbItems = await page.queryAll(fallback);
  assert.ok(fbItems.length > 0, "Mobile menu toggle button not found");
  await page.click(fallback);
  return fallback;
}
