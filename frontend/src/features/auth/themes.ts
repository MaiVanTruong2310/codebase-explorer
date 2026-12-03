/**
 * Danh sách giao diện chọn được. `base` là `data-theme` (dark | light, định nghĩa ở
 * styles/tokens.css); `palette` là `data-palette` chồng lên nền đó (styles/themes.css và
 * styles/themes-extra.css), null nghĩa là bộ màu gốc. Thêm giao diện: thêm một mục ở đây,
 * thêm khối CSS (themes-extra.css), thêm nhánh trong public/theme-init.js (file tĩnh, không
 * import được module này) và thêm id vào danh sách trong scripts/check-theme-contrast.mjs.
 */
export type BaseTheme = "dark" | "light";
export type ThemeId =
  | "dark"
  | "light"
  | "dracula"
  | "nord"
  | "solarized"
  | "tokyo"
  | "onedark"
  | "gruvbox"
  | "catppuccin"
  | "rosepine"
  | "github"
  | "contrast";

export interface ThemeDef {
  id: ThemeId;
  label: string;
  description: string;
  base: BaseTheme;
  palette: string | null;
}

export const THEMES: ThemeDef[] = [
  { id: "dark", label: "Tối", description: "Mặc định, nền gần đen ánh lam.", base: "dark", palette: null },
  { id: "light", label: "Sáng", description: "Nền sáng, chữ đậm.", base: "light", palette: null },
  { id: "dracula", label: "Dracula", description: "Tím và hồng trên nền xanh than.", base: "dark", palette: "dracula" },
  { id: "nord", label: "Nord", description: "Xanh băng dịu mắt, tông lạnh.", base: "dark", palette: "nord" },
  { id: "tokyo", label: "Tokyo Night", description: "Xanh tím về đêm, nổi bật mà dịu.", base: "dark", palette: "tokyo" },
  { id: "onedark", label: "One Dark", description: "Xám xanh quen thuộc của trình soạn code.", base: "dark", palette: "onedark" },
  { id: "gruvbox", label: "Gruvbox Dark", description: "Nâu ấm, vàng và cam kiểu retro.", base: "dark", palette: "gruvbox" },
  { id: "catppuccin", label: "Catppuccin Mocha", description: "Pastel êm trên nền tím than.", base: "dark", palette: "catppuccin" },
  { id: "rosepine", label: "Rosé Pine", description: "Hồng và tím nhạt, tối giản.", base: "dark", palette: "rosepine" },
  { id: "contrast", label: "Tương phản cao", description: "Đen tuyền, chữ trắng, vàng nổi bật.", base: "dark", palette: "contrast" },
  { id: "solarized", label: "Solarized Light", description: "Nền kem ấm, ít chói.", base: "light", palette: "solarized" },
  { id: "github", label: "GitHub Light", description: "Trắng sạch, xanh dương quen mắt.", base: "light", palette: "github" },
];

export const DEFAULT_THEME: ThemeId = "dark";

/** Thứ tự ưu tiên của các giao diện hiện trong menu chọn nhanh (còn lại nằm ở trang Giao diện). */
export const QUICK_THEME_IDS: ThemeId[] = ["dark", "light", "dracula", "nord", "tokyo"];
export const QUICK_SLOTS = 5;

export function themeById(id: string): ThemeDef | undefined {
  return THEMES.find((t) => t.id === id);
}

/**
 * Các giao diện hiện trong menu chọn nhanh: đủ QUICK_SLOTS ô, luôn có giao diện đang dùng
 * (nếu nó không thuộc danh sách ưu tiên thì thay ô cuối).
 */
export function quickThemes(currentId: string): ThemeDef[] {
  const ids: string[] = QUICK_THEME_IDS.slice(0, QUICK_SLOTS);
  if (themeById(currentId) && !ids.includes(currentId)) ids[ids.length - 1] = currentId;
  return ids.map((id) => themeById(id)).filter((t): t is ThemeDef => t !== undefined);
}
