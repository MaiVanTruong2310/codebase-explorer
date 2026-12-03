import { create } from "zustand";
import { type BaseTheme, DEFAULT_THEME, type ThemeId, themeById } from "./themes";

/** "system" theo hệ điều hành (chỉ chọn sáng hoặc tối gốc); còn lại là một giao diện cụ thể. */
export type ThemePreference = ThemeId | "system";
export type ResolvedTheme = BaseTheme;

export const THEME_STORAGE_KEY = "ce.theme";

interface ThemeState {
  theme: ThemePreference;
  /** Nền cơ bản (dark | light) của giao diện đang áp dụng. */
  resolvedTheme: ResolvedTheme;
  /** Bộ màu chồng lên nền cơ bản, null nếu dùng bộ gốc. */
  palette: string | null;
  setTheme: (theme: ThemePreference) => void;
  toggleTheme: () => void;
  syncSystemTheme: () => void;
  /** Xem thử một giao diện mà không lưu (chỉ đổi thuộc tính trên <html>); null thì khôi phục. */
  previewTheme: (id: ThemeId | null) => void;
  /** Xoá giao diện đã lưu trong trình duyệt này và quay về mặc định. */
  resetTheme: () => void;
}

function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return "dark";
  }
  if (window.matchMedia("(prefers-color-scheme: light)").matches) {
    return "light";
  }
  return "dark";
}

function readStoredTheme(): ThemePreference {
  if (typeof window === "undefined") return DEFAULT_THEME;
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "system" || (raw !== null && themeById(raw))) {
      return raw as ThemePreference;
    }
  } catch {
    // Bỏ qua lỗi đọc localStorage trong môi trường hạn chế
  }
  // Chưa chọn (hoặc giá trị lạ): mặc định tối, không theo hệ điều hành.
  return DEFAULT_THEME;
}

function resolve(pref: ThemePreference): { base: ResolvedTheme; palette: string | null } {
  if (pref === "system") return { base: getSystemTheme(), palette: null };
  const def = themeById(pref);
  return def ? { base: def.base, palette: def.palette } : { base: "dark", palette: null };
}

function applyThemeToDom(pref: ThemePreference): { base: ResolvedTheme; palette: string | null } {
  const resolved = resolve(pref);
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    root.setAttribute("data-theme", resolved.base);
    if (resolved.palette) root.setAttribute("data-palette", resolved.palette);
    else root.removeAttribute("data-palette");
  }
  return resolved;
}

const initialPref = readStoredTheme();
const initial = resolve(initialPref);

/** Kho quản lý giao diện đồng bộ với tokens.css và themes.css. */
export const useThemeStore = create<ThemeState>((set, get) => ({
  theme: initialPref,
  resolvedTheme: initial.base,
  palette: initial.palette,
  setTheme: (theme) => {
    try {
      if (typeof window !== "undefined") {
        window.localStorage.setItem(THEME_STORAGE_KEY, theme);
      }
    } catch {
      // Bỏ qua lỗi ghi localStorage
    }
    const { base, palette } = applyThemeToDom(theme);
    set({ theme, resolvedTheme: base, palette });
  },
  toggleTheme: () => {
    // Nút sáng/tối nhanh: lật nền cơ bản và quay về bộ màu gốc của nền đó.
    const next: ThemePreference = get().resolvedTheme === "dark" ? "light" : "dark";
    get().setTheme(next);
  },
  syncSystemTheme: () => {
    const { base, palette } = applyThemeToDom(get().theme);
    set({ resolvedTheme: base, palette });
  },
  previewTheme: (id) => {
    // Chỉ chạm DOM: không ghi localStorage, không đổi state. Khôi phục = áp lại giao diện đã chọn.
    applyThemeToDom(id ?? get().theme);
  },
  resetTheme: () => {
    try {
      if (typeof window !== "undefined") window.localStorage.removeItem(THEME_STORAGE_KEY);
    } catch {
      // Bỏ qua lỗi xoá localStorage
    }
    const { base, palette } = applyThemeToDom(DEFAULT_THEME);
    set({ theme: DEFAULT_THEME, resolvedTheme: base, palette });
  },
}));

let themeInitialized = false;

/** Khởi tạo giao diện ban đầu và lắng nghe thay đổi prefers-color-scheme từ hệ điều hành. */
export function initTheme(): void {
  const pref = readStoredTheme();
  const { base, palette } = applyThemeToDom(pref);
  useThemeStore.setState({ theme: pref, resolvedTheme: base, palette });

  if (themeInitialized || typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return;
  }
  themeInitialized = true;

  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const onChange = () => {
    useThemeStore.getState().syncSystemTheme();
  };

  if (typeof media.addEventListener === "function") {
    media.addEventListener("change", onChange);
  }
}
