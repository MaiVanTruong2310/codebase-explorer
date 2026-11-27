import { useEffect, useId, useRef, useState } from "react";
import { Link, NavLink, useRouter } from "../../app/router";
import { useAuthStore } from "../../features/auth/authStore";
import { useThemeStore } from "../../features/auth/themeStore";
import { ButtonLink } from "../ui/Button";
import {
  BrandMark,
  ChevronDownIcon,
  CloseIcon,
  LayersIcon,
  LogOutIcon,
  MenuIcon,
  MoonIcon,
  SunIcon,
  UserIcon,
} from "../ui/Icons";
import { toast } from "../ui/Toast";

const NAV_ITEMS = [
  { to: "/", label: "Trang chủ", end: true },
  { to: "/pricing", label: "Bảng giá", end: false },
  { to: "/docs", label: "Tài liệu", end: false },
  { to: "/security", label: "Bảo mật", end: false },
  { to: "/changelog", label: "Cập nhật", end: false },
];

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "CE";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

/** Thanh đầu trang dính (sticky) hỗ trợ điều hướng, đổi giao diện và mobile drawer truy cập. */
export function SiteHeader() {
  const { pathname, navigate } = useRouter();
  const session = useAuthStore((s) => s.session);
  const logout = useAuthStore((s) => s.logout);
  const resolvedTheme = useThemeStore((s) => s.resolvedTheme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  const [menuOpen, setMenuOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const menuId = useId();
  const userMenuRef = useRef<HTMLDivElement | null>(null);
  const userTriggerRef = useRef<HTMLButtonElement | null>(null);
  const menuBtnRef = useRef<HTMLButtonElement | null>(null);
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const wasDrawerOpen = useRef(false);

  // Tự động đóng menu và drawer khi chuyển trang
  useEffect(() => {
    setMenuOpen(false);
    setDrawerOpen(false);
  }, [pathname]);

  // Đóng dropdown tài khoản khi nhấn Escape hoặc click ra ngoài
  useEffect(() => {
    if (!menuOpen) return;

    function onPointerDown(event: PointerEvent) {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        setMenuOpen(false);
        userTriggerRef.current?.focus();
      }
    }

    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [menuOpen]);

  // Quản lý focus trap, khóa cuộn body và phím Escape cho Mobile Drawer
  useEffect(() => {
    if (drawerOpen) {
      wasDrawerOpen.current = true;
      const previousOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      window.requestAnimationFrame(() => {
        closeBtnRef.current?.focus();
      });

      function onKeyDown(event: KeyboardEvent) {
        if (event.key === "Escape") {
          event.preventDefault();
          setDrawerOpen(false);
          return;
        }
        if (event.key === "Tab" && drawerRef.current) {
          const focusables = drawerRef.current.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
          );
          if (focusables.length === 0) return;
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }
      }

      window.addEventListener("keydown", onKeyDown);
      return () => {
        document.body.style.overflow = previousOverflow;
        window.removeEventListener("keydown", onKeyDown);
      };
    } else if (wasDrawerOpen.current) {
      wasDrawerOpen.current = false;
      menuBtnRef.current?.focus();
    }
    return undefined;
  }, [drawerOpen]);

  function handleLogout() {
    logout();
    setMenuOpen(false);
    setDrawerOpen(false);
    toast.info("Đã đăng xuất khỏi phiên làm việc.");
    navigate("/");
  }

  const themeLabel =
    resolvedTheme === "dark" ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối";

  return (
    <>
      <header className="site-header">
      <div className="site-container site-header-inner">
        <Link to="/" className="site-brand">
          <BrandMark size={24} />
          <span>Codebase Explorer</span>
        </Link>

        <nav className="site-nav" aria-label="Điều hướng chính">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className="site-nav-link">
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="site-header-actions">
          <button
            type="button"
            className="site-theme-btn"
            onClick={toggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
          >
            {resolvedTheme === "dark" ? <SunIcon size={17} /> : <MoonIcon size={17} />}
          </button>

          {session ? (
            <>
              <ButtonLink to="/console" variant="primary" size="sm">
                Vào console
              </ButtonLink>
              <div className="site-user-menu" ref={userMenuRef}>
                <button
                  ref={userTriggerRef}
                  type="button"
                  className="site-user-trigger"
                  aria-expanded={menuOpen}
                  aria-haspopup="menu"
                  aria-controls={menuId}
                  onClick={() => setMenuOpen((prev) => !prev)}
                >
                  <span className="site-user-avatar" aria-hidden="true">
                    {getInitials(session.name)}
                  </span>
                  <span className="site-user-name">{session.name}</span>
                  <ChevronDownIcon size={15} />
                </button>

                {menuOpen ? (
                  <div id={menuId} role="menu" className="site-user-dropdown">
                    <div className="site-user-dropdown-head">
                      <div className="site-user-dropdown-name">{session.name}</div>
                      <div className="site-user-dropdown-email">{session.email}</div>
                    </div>
                    <Link
                      to="/console"
                      role="menuitem"
                      className="site-user-dropdown-item"
                      onClick={() => setMenuOpen(false)}
                    >
                      <LayersIcon size={15} />
                      <span>Vào console</span>
                    </Link>
                    <Link
                      to="/console/settings"
                      role="menuitem"
                      className="site-user-dropdown-item"
                      onClick={() => setMenuOpen(false)}
                    >
                      <UserIcon size={15} />
                      <span>Cài đặt tài khoản</span>
                    </Link>
                    <button
                      type="button"
                      role="menuitem"
                      className="site-user-dropdown-item site-user-dropdown-item--danger"
                      onClick={handleLogout}
                    >
                      <LogOutIcon size={15} />
                      <span>Đăng xuất</span>
                    </button>
                  </div>
                ) : null}
              </div>
            </>
          ) : (
            <>
              <ButtonLink to="/login" variant="ghost" size="sm">
                Đăng nhập
              </ButtonLink>
              <ButtonLink to="/register" variant="primary" size="sm">
                Bắt đầu miễn phí
              </ButtonLink>
            </>
          )}
        </div>

        <div className="site-mobile-controls">
          <button
            type="button"
            className="site-theme-btn"
            onClick={toggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
            aria-hidden={drawerOpen ? "true" : undefined}
            tabIndex={drawerOpen ? -1 : 0}
          >
            {resolvedTheme === "dark" ? <SunIcon size={17} /> : <MoonIcon size={17} />}
          </button>

          <button
            ref={menuBtnRef}
            type="button"
            className="site-mobile-toggle"
            aria-expanded={drawerOpen}
            aria-controls="mobile-nav-drawer"
            aria-label={drawerOpen ? "Đóng menu" : "Mở menu điều hướng"}
            onClick={() => setDrawerOpen((prev) => !prev)}
          >
            {drawerOpen ? <CloseIcon size={19} /> : <MenuIcon size={19} />}
          </button>
        </div>
      </div>
      </header>

      {drawerOpen ? (
        <>
          <div
            className="site-drawer-backdrop"
            aria-hidden="true"
            onClick={() => setDrawerOpen(false)}
          />
          <div
            ref={drawerRef}
            id="mobile-nav-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Menu điều hướng"
            className="site-drawer"
          >
            <div className="site-drawer-header">
              <Link
                to="/"
                className="site-brand"
                onClick={() => setDrawerOpen(false)}
              >
                <BrandMark size={22} />
                <span>Codebase Explorer</span>
              </Link>
              <div className="site-cluster site-cluster--sm">
                <button
                  type="button"
                  className="site-theme-btn"
                  onClick={toggleTheme}
                  aria-label={themeLabel}
                  title={themeLabel}
                >
                  {resolvedTheme === "dark" ? <SunIcon size={17} /> : <MoonIcon size={17} />}
                </button>
                <button
                  ref={closeBtnRef}
                  type="button"
                  className="site-theme-btn"
                  aria-label="Đóng menu điều hướng"
                  onClick={() => setDrawerOpen(false)}
                >
                  <CloseIcon size={18} />
                </button>
              </div>
            </div>

            <nav className="site-drawer-nav" aria-label="Điều hướng di động">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className="site-nav-link"
                  onClick={() => setDrawerOpen(false)}
                >
                  {item.label}
                </NavLink>
              ))}
              <NavLink
                to="/contact"
                className="site-nav-link"
                onClick={() => setDrawerOpen(false)}
              >
                Liên hệ tư vấn
              </NavLink>
            </nav>

            <div className="site-drawer-footer">
              {session ? (
                <>
                  <ButtonLink
                    to="/console"
                    variant="primary"
                    size="md"
                    fullWidth
                    onClick={() => setDrawerOpen(false)}
                  >
                    Vào console
                  </ButtonLink>
                  <ButtonLink
                    to="/console/settings"
                    variant="secondary"
                    size="md"
                    fullWidth
                    onClick={() => setDrawerOpen(false)}
                  >
                    Cài đặt ({session.name})
                  </ButtonLink>
                  <button
                    type="button"
                    className="ce-btn ce-btn--ghost ce-btn--md ce-btn--full"
                    onClick={handleLogout}
                  >
                    Đăng xuất
                  </button>
                </>
              ) : (
                <>
                  <ButtonLink
                    to="/register"
                    variant="primary"
                    size="md"
                    fullWidth
                    onClick={() => setDrawerOpen(false)}
                  >
                    Bắt đầu miễn phí
                  </ButtonLink>
                  <ButtonLink
                    to="/login"
                    variant="secondary"
                    size="md"
                    fullWidth
                    onClick={() => setDrawerOpen(false)}
                  >
                    Đăng nhập
                  </ButtonLink>
                </>
              )}
            </div>
          </div>
        </>
      ) : null}
    </>
  );
}
