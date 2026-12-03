// Kiểm tra tương phản (WCAG) của mọi giao diện, đọc thẳng từ styles/tokens.css, themes.css và
// themes-extra.css. Chạy: node scripts/check-theme-contrast.mjs  (thoát mã 1 nếu có mục chưa đạt).
//
// Chỉ kiểm các biến màu gốc khai báo dạng hex. Biến suy ra bằng color-mix (themes-extra.css) bị
// bỏ qua vì phụ thuộc cách trộn lúc vẽ. Ngưỡng: chữ chính và chữ phụ 4.5, chữ trên nút màu nhấn
// 4.5, màu cú pháp trên nền code 4.5 (chú thích 3.0), màu trạng thái trên nền 3.0.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const styles = join(here, "..", "src", "styles");
const css = ["tokens.css", "themes.css", "themes-extra.css"]
  .map((f) => readFileSync(join(styles, f), "utf8"))
  .join("\n")
  .replace(/\/\*[\s\S]*?\*\//g, "");

/** theme -> { biến: giá trị }; "dark" và "light" là nền cơ bản. */
const blocks = [];
for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  const selector = m[1].trim();
  const vars = {};
  for (const d of m[2].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) vars[d[1]] = d[2].trim();
  blocks.push({ selector, vars });
}

const palettes = new Map(); // id -> { base, vars }
for (const { selector, vars } of blocks) {
  const pm = selector.match(/\[data-theme="(dark|light)"\]\[data-palette="([\w-]+)"\]/);
  if (pm) palettes.set(pm[2], { base: pm[1], vars: { ...(palettes.get(pm[2])?.vars ?? {}), ...vars } });
}
const baseVars = (base) => {
  let out = {};
  for (const { selector, vars } of blocks) {
    if (selector.includes("data-palette")) continue;
    if (selector.includes(`[data-theme="${base}"]`)) out = { ...out, ...vars };
  }
  return out;
};

const themes = [
  { id: base_id("dark"), vars: baseVars("dark") },
  { id: base_id("light"), vars: baseVars("light") },
  ...[...palettes].map(([id, p]) => ({ id, vars: { ...baseVars(p.base), ...p.vars } })),
];
function base_id(b) {
  return b;
}

function rgb(hex) {
  const h = hex.replace("#", "");
  const f = h.length === 3 ? [...h].map((c) => c + c).join("") : h;
  return [0, 2, 4].map((i) => Number.parseInt(f.slice(i, i + 2), 16));
}
function lum(hex) {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a, b) {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}
const isHex = (v) => typeof v === "string" && /^#[0-9a-f]{3,8}$/i.test(v) && v.length <= 7;

let failed = 0;
for (const { id, vars } of themes) {
  const rows = [];
  const check = (label, fg, bgs, min) => {
    const f = vars[fg];
    if (!isHex(f)) return;
    for (const bgName of bgs) {
      const b = vars[bgName];
      if (!isHex(b)) continue;
      const r = ratio(f, b);
      rows.push({ label: `${fg} / ${bgName}`, r, min, ok: r >= min });
    }
  };
  check("text", "--text", ["--bg", "--surface", "--surface-2"], 4.5);
  check("muted", "--muted", ["--bg", "--surface", "--surface-2"], 4.5);
  check("accent", "--accent", ["--bg", "--surface-2"], 3);
  check("on-accent", "--on-accent", ["--accent"], 4.5);
  for (const s of ["keyword", "string", "number", "function", "type", "operator"]) {
    check(s, `--syn-${s}`, ["--surface-2"], 4.5);
  }
  check("comment", "--syn-comment", ["--surface-2"], 3);
  for (const s of ["success", "danger", "warn"]) check(s, `--${s}`, ["--bg", "--surface"], 3);
  check("code-text", "--code-text", ["--code-bg"], 4.5);

  const bad = rows.filter((r) => !r.ok);
  failed += bad.length;
  console.log(`${bad.length === 0 ? "OK  " : "FAIL"} ${id} (${rows.length} phép đo)`);
  for (const r of bad) console.log(`       ${r.label}: ${r.r.toFixed(2)} < ${r.min}`);
}
if (failed > 0) {
  console.log(`\n${failed} phép đo chưa đạt.`);
  process.exit(1);
}
console.log("\nTất cả đạt.");
