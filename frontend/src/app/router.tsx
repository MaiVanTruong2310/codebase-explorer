import {
  Component,
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import type { AnchorHTMLAttributes, ErrorInfo, ReactNode } from "react";
import { useAuthStore } from "../features/auth/authStore";

export interface AppRoute {
  path: string;
  title: string;
  element: ReactNode;
}

interface RouterLocation {
  pathname: string;
  search: string;
  hash: string;
}

interface RouterContextValue extends RouterLocation {
  fullPath: string;
  navigate: (to: string, opts?: { replace?: boolean }) => void;
}

const RouterContext = createContext<RouterContextValue | null>(null);
const ParamsContext = createContext<Record<string, string>>({});

function normalizePathname(pathname: string): string {
  if (!pathname || pathname === "/") return "/";
  const trimmed = pathname.replace(/\/+$/, "");
  return trimmed || "/";
}

function normalizeLegacyHash(): void {
  if (typeof window === "undefined") return;
  if (
    window.location.pathname === "/" &&
    window.location.hash.startsWith("#/repo/")
  ) {
    window.history.replaceState(
      window.history.state,
      "",
      `/app${window.location.search}${window.location.hash}`,
    );
  }
}

function readLocation(): RouterLocation {
  if (typeof window === "undefined") {
    return { pathname: "/", search: "", hash: "" };
  }
  normalizeLegacyHash();
  return {
    pathname: normalizePathname(window.location.pathname),
    search: window.location.search,
    hash: window.location.hash,
  };
}

/** Khớp mẫu route tĩnh, tham số (:slug) hoặc wildcard (*). */
export function matchRoute(pattern: string, pathname: string): Record<string, string> | null {
  const cleanPath = normalizePathname(pathname);
  if (pattern === "*") return {};
  if (pattern.endsWith("/*")) {
    const base = normalizePathname(pattern.slice(0, -2));
    if (cleanPath === base || cleanPath.startsWith(`${base}/`)) {
      return { "*": cleanPath.slice(base.length + 1) };
    }
    return null;
  }

  const cleanPattern = normalizePathname(pattern);
  const patternParts = cleanPattern.split("/").filter(Boolean);
  const pathParts = cleanPath.split("/").filter(Boolean);

  if (patternParts.length !== pathParts.length) return null;

  const params: Record<string, string> = {};
  for (let i = 0; i < patternParts.length; i += 1) {
    const pat = patternParts[i];
    const val = pathParts[i];
    if (pat.startsWith(":")) {
      try {
        params[pat.slice(1)] = decodeURIComponent(val);
      } catch {
        return null;
      }
    } else if (pat !== val) {
      return null;
    }
  }
  return params;
}

/** Bộ cung cấp định tuyến SPA dùng History API và hỗ trợ legacy hash #/repo/<id>. */
export function RouterProvider({ children }: { children: ReactNode }) {
  const [location, setLocation] = useState<RouterLocation>(() => readLocation());

  useEffect(() => {
    const sync = () => setLocation(readLocation());
    window.addEventListener("popstate", sync);
    window.addEventListener("hashchange", sync);
    return () => {
      window.removeEventListener("popstate", sync);
      window.removeEventListener("hashchange", sync);
    };
  }, []);

  const navigate = useCallback((to: string, opts?: { replace?: boolean }) => {
    if (typeof window === "undefined") return;
    if (/^(https?:|mailto:|tel:)/i.test(to)) {
      window.location.assign(to);
      return;
    }

    const url = new URL(to, window.location.origin);
    const nextUrl = `${normalizePathname(url.pathname)}${url.search}${url.hash}`;

    if (opts?.replace) {
      window.history.replaceState(null, "", nextUrl);
    } else {
      window.history.pushState(null, "", nextUrl);
    }

    setLocation(readLocation());

    if (url.hash && !url.hash.startsWith("#/")) {
      const targetId = url.hash.slice(1);
      window.requestAnimationFrame(() => {
        document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth" });
      });
    } else {
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  }, []);

  const value = useMemo<RouterContextValue>(
    () => ({
      ...location,
      fullPath: `${location.pathname}${location.search}${location.hash}`,
      navigate,
    }),
    [location, navigate],
  );

  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
}

/** Hook truy cập vị trí URL hiện tại và hàm điều hướng SPA. */
export function useRouter(): RouterContextValue {
  const ctx = useContext(RouterContext);
  if (!ctx) {
    throw new Error("useRouter phải được dùng bên trong RouterProvider.");
  }
  return ctx;
}

/** Hook đọc tham số động trên URL (ví dụ :slug). */
export function useParams<T extends Record<string, string>>(): Partial<T> {
  return useContext(ParamsContext) as Partial<T>;
}

/** Hook đọc và cập nhật query string trên URL. */
export function useSearchParams(): [
  URLSearchParams,
  (next: URLSearchParams | Record<string, string>, opts?: { replace?: boolean }) => void,
] {
  const { pathname, search, hash, navigate } = useRouter();
  const params = useMemo(() => new URLSearchParams(search), [search]);

  const setSearchParams = useCallback(
    (next: URLSearchParams | Record<string, string>, opts?: { replace?: boolean }) => {
      const sp = next instanceof URLSearchParams ? next : new URLSearchParams(next);
      const qs = sp.toString();
      navigate(`${pathname}${qs ? `?${qs}` : ""}${hash}`, opts);
    },
    [pathname, hash, navigate],
  );

  return [params, setSearchParams];
}

export interface LinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> {
  to: string;
  replace?: boolean;
}

/** Thẻ liên kết SPA tôn trọng tổ hợp phím mở tab mới và liên kết ngoài. */
export function Link({ to, replace, onClick, target, ...rest }: LinkProps) {
  const { navigate } = useRouter();
  const isExternal = /^(https?:|mailto:|tel:)/i.test(to);

  return (
    <a
      href={to}
      target={target}
      onClick={(event) => {
        onClick?.(event);
        if (
          event.defaultPrevented ||
          isExternal ||
          target === "_blank" ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey ||
          event.button !== 0
        ) {
          return;
        }
        event.preventDefault();
        navigate(to, { replace });
      }}
      {...rest}
    />
  );
}

export interface NavLinkProps extends Omit<LinkProps, "className"> {
  end?: boolean;
  className?: string | ((state: { isActive: boolean }) => string);
}

/** Liên kết điều hướng tự động gắn aria-current="page" khi khớp route. */
export function NavLink({ to, end = false, className, ...rest }: NavLinkProps) {
  const { pathname } = useRouter();
  const targetPath = normalizePathname(to.split(/[?#]/)[0] || "/");
  const isActive = end
    ? pathname === targetPath
    : pathname === targetPath || (targetPath !== "/" && pathname.startsWith(`${targetPath}/`));

  const resolvedClass =
    typeof className === "function" ? className({ isActive }) : className;

  return (
    <Link
      to={to}
      aria-current={isActive ? "page" : undefined}
      className={resolvedClass}
      {...rest}
    />
  );
}

/** Bộ khớp và render route đầu tiên tương thích, đồng thời cập nhật document.title. */
export function RouteSwitch({ routes }: { routes: AppRoute[] }) {
  const { pathname } = useRouter();

  const matched = useMemo(() => {
    for (const route of routes) {
      const params = matchRoute(route.path, pathname);
      if (params !== null) {
        return { route, params };
      }
    }
    return null;
  }, [routes, pathname]);

  useEffect(() => {
    if (matched) {
      document.title = matched.route.title;
    }
  }, [matched]);

  if (!matched) return null;

  return (
    <ParamsContext.Provider value={matched.params}>
      {matched.route.element}
    </ParamsContext.Provider>
  );
}

/**
 * Chuyển hướng (replace) sang `to`; `keepQuery` giữ lại ?query và #hash hiện tại, dùng cho
 * đường dẫn cũ đổi chỗ (ví dụ /profile?tab=security -> /console/settings?tab=security).
 * `to` phải là đường dẫn nội bộ cố định trong code, không lấy từ input người dùng.
 */
export function Navigate({ to, keepQuery = false }: { to: string; keepQuery?: boolean }) {
  const { search, hash, navigate } = useRouter();
  useEffect(() => {
    navigate(keepQuery ? `${to}${search}${hash}` : to, { replace: true });
  }, [to, keepQuery, search, hash, navigate]);
  return null;
}

/** Bảo vệ route yêu cầu đăng nhập; chuyển hướng kèm ?returnTo= khi chưa có session. */
export function ProtectedRoute({
  children,
  redirectTo = "/login",
}: {
  children: ReactNode;
  redirectTo?: string;
}) {
  const session = useAuthStore((s) => s.session);
  const { fullPath, navigate } = useRouter();

  const needsOnboarding = session?.source === "api" && session.onboarding !== undefined;

  useEffect(() => {
    if (!session) {
      navigate(`${redirectTo}?returnTo=${encodeURIComponent(fullPath)}`, { replace: true });
    } else if (needsOnboarding) {
      // Tài khoản mới qua GitHub/Google chưa hoàn tất hồ sơ: hoàn tất trước khi vào console.
      navigate(`/welcome?returnTo=${encodeURIComponent(fullPath)}`, { replace: true });
    }
  }, [session, needsOnboarding, redirectTo, fullPath, navigate]);

  if (!session || needsOnboarding) {
    return null;
  }

  return <>{children}</>;
}

interface ErrorBoundaryProps {
  children: ReactNode;
  fallback?: ReactNode | ((reset: () => void) => ReactNode);
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage?: string;
}

/** Ranh giới bắt lỗi runtime React và hiển thị màn hình khôi phục an toàn. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error instanceof Error ? `${error.name}: ${error.message}` : String(error),
    };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Giữ sạch console ở chế độ demo/production, không rò rỉ dữ liệu nhạy cảm
  }

  reset = (): void => {
    this.setState({ hasError: false });
  };

  render(): ReactNode {
    if (this.state.hasError) {
      if (typeof this.props.fallback === "function") {
        return this.props.fallback(this.reset);
      }
      if (this.props.fallback) {
        return this.props.fallback;
      }
      return (
        <div className="site-shell site-dot-grid">
          <main className="site-main ce-error-shell">
            <div className="site-container">
              <div
                className="ce-card ce-card--elevated ce-error-card"
                data-error-message={this.state.errorMessage}
              >
                <span className="ce-badge ce-badge--danger ce-badge--md ce-badge--mono">
                  HTTP 500
                </span>
                <h1 className="site-h2">500 — Đã xảy ra sự cố tạm thời</h1>
                <p className="site-lead">
                  Ứng dụng gặp lỗi không mong muốn. Bạn có thể thử tải lại giao diện, mở Demo
                  Sandbox hoặc báo sự cố.
                </p>
                <div className="site-cluster">
                  <button
                    type="button"
                    className="ce-btn ce-btn--primary ce-btn--md"
                    onClick={this.reset}
                  >
                    Thử lại
                  </button>
                  <a href="/app?demo=1" className="ce-btn ce-btn--soft ce-btn--md">
                    Mở Demo Sandbox
                  </a>
                  <a href="/contact" className="ce-btn ce-btn--secondary ce-btn--md">
                    Báo sự cố
                  </a>
                  <a href="/" className="ce-btn ce-btn--ghost ce-btn--md">
                    Về trang chủ
                  </a>
                </div>
              </div>
            </div>
          </main>
        </div>
      );
    }
    return this.props.children;
  }
}
