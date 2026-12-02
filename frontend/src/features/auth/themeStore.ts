import { create } from "zustand";

export type ThemePreference = "dark" | "light" | "system";
export type ResolvedTheme = "dark" | "light";

const THEME_STORAGE_KEY = "ce.theme";

interface ThemeState {
  theme: ThemePreference;
  resolvedTheme: ResolvedTheme;
  setTheme: (theme: ThemePreference) => void;
  toggleTheme: () => void;
  syncSystemTheme: () => void;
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
  if (typeof window === "undefined") return "dark";
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    // "system" cũ (hoặc giá trị lạ) coi như chưa chọn: mặc định tối, khớp theme-init.js.
    if (raw === "dark" || raw === "light") {
      return raw;
    }
  } catch {
    // Bỏ qua lỗi đọc localStorage trong môi trường hạn chế
  }
  return "dark";
}

function resolveTheme(pref: ThemePreference): ResolvedTheme {
  return pref === "system" ? getSystemTheme() : pref;
}

function applyThemeToDom(pref: ThemePreference): ResolvedTheme {
  const resolved = resolveTheme(pref);
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("data-theme", resolved);
  }
  return resolved;
}

const initialPref = readStoredTheme();

/** Kho quản lý giao diện Sáng / Tối / Hệ thống đồng bộ với tokens.css. */
export const useThemeStore = create<ThemeState>((set, get) => ({
  theme: initialPref,
  resolvedTheme: resolveTheme(initialPref),
  setTheme: (theme) => {
    try {
      if (typeof window !== "undefined") {
        window.localStorage.setItem(THEME_STORAGE_KEY, theme);
      }
    } catch {
      // Bỏ qua lỗi ghi localStorage
    }
    const resolvedTheme = applyThemeToDom(theme);
    set({ theme, resolvedTheme });
  },
  toggleTheme: () => {
    const next: ThemePreference = get().resolvedTheme === "dark" ? "light" : "dark";
    get().setTheme(next);
  },
  syncSystemTheme: () => {
    const current = get().theme;
    const resolvedTheme = applyThemeToDom(current);
    set({ resolvedTheme });
  },
}));

let themeInitialized = false;

/** Khởi tạo giao diện ban đầu và lắng nghe thay đổi prefers-color-scheme từ hệ điều hành. */
export function initTheme(): void {
  const pref = readStoredTheme();
  const resolvedTheme = applyThemeToDom(pref);
  useThemeStore.setState({ theme: pref, resolvedTheme });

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
