/**
 * Danh sách giao diện chọn được. `base` là `data-theme` (dark | light, định nghĩa ở
 * styles/tokens.css); `palette` là `data-palette` chồng lên nền đó (styles/themes.css), null
 * nghĩa là bộ màu gốc. Thêm giao diện: thêm một mục ở đây, thêm khối CSS ở themes.css, và
 * thêm nhánh tương ứng trong public/theme-init.js (file tĩnh, không import được module này).
 */
export type BaseTheme = "dark" | "light";
export type ThemeId = "dark" | "light" | "dracula" | "nord" | "solarized";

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
  {
    id: "dracula",
    label: "Dracula",
    description: "Tím và hồng trên nền xanh than.",
    base: "dark",
    palette: "dracula",
  },
  {
    id: "nord",
    label: "Nord",
    description: "Xanh băng dịu mắt, tông lạnh.",
    base: "dark",
    palette: "nord",
  },
  {
    id: "solarized",
    label: "Solarized Light",
    description: "Nền kem ấm, ít chói.",
    base: "light",
    palette: "solarized",
  },
];

export const DEFAULT_THEME: ThemeId = "dark";

export function themeById(id: string): ThemeDef | undefined {
  return THEMES.find((t) => t.id === id);
}
