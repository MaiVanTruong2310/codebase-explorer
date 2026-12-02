import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, Navigate, useRouter } from "../../app/router";
import {
  BrandMark,
  BuildingIcon,
  ClockIcon,
  CreditCardIcon,
  LayersIcon,
  LogOutIcon,
  MoonIcon,
  SlidersIcon,
  SunIcon,
} from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { useThemeStore } from "../auth/themeStore";
import "../../styles/console.css";
import { NavCollapseButton, useNavCollapsed } from "../console/NavCollapse";
import { ScrollTopButton } from "../console/ScrollTopButton";
import "../../styles/ops.css";
import { useOpsAuth } from "./opsAuth";

/** Đường dẫn khu vực Operator. Không có liên kết nào từ trang giới thiệu hay console. */
export const OPS_PATHS = {
  login: "/ops/login",
  home: "/ops",
  tenants: "/ops/tenants",
  companies: "/ops/companies",
  leads: "/ops/leads",
  pricing: "/ops/pricing",
  planRequests: "/ops/plan-requests",
  audit: "/ops/audit",
  maintenance: "/ops/maintenance",
} as const;

const IDLE_LIMIT_MS = 15 * 60 * 1000;
const ACTIVITY_EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

const NAV = [
  { to: OPS_PATHS.home, label: "Tổng quan", icon: <LayersIcon size={16} /> },
  { to: OPS_PATHS.tenants, label: "Công ty", icon: <BuildingIcon size={16} /> },
  { to: OPS_PATHS.leads, label: "Yêu cầu tư vấn", icon: <ClockIcon size={16} /> },
  { to: OPS_PATHS.companies, label: "Công ty Enterprise", icon: <BuildingIcon size={16} /> },
  { to: OPS_PATHS.pricing, label: "Bảng giá", icon: <CreditCardIcon size={16} /> },
  { to: OPS_PATHS.planRequests, label: "Duyệt nâng gói", icon: <CreditCardIcon size={16} /> },
  { to: OPS_PATHS.audit, label: "Nhật ký thao tác", icon: <ClockIcon size={16} /> },
  { to: OPS_PATHS.maintenance, label: "Bảo trì", icon: <SlidersIcon size={16} /> },
];

/**
 * Chỉ render nội dung khi backend xác nhận có phiên Operator; nếu không thì về trang đăng
 * nhập Operator. Lần đầu mở khu Operator thì hỏi backend trước (cookie HttpOnly, giao diện
 * không tự đọc được).
 */
export function RequireOperator({ children }: { children: ReactNode }) {
  const session = useOpsAuth((s) => s.session);
  const status = useOpsAuth((s) => s.status);
  const check = useOpsAuth((s) => s.check);
  useEffect(() => {
    if (status === "unknown") void check();
  }, [status, check]);
  if (status === "unknown" || status === "checking") return null;
  if (!session) return <Navigate to={OPS_PATHS.login} />;
  return <>{children}</>;
}

function useNoIndex() {
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    return () => meta.remove();
  }, []);
}

/**
 * Khung khu vực Operator (chủ nền tảng). Dùng lại bố cục console nhưng tách phiên:
 * phiên Operator là cookie HttpOnly của backend (ops/operator_auth.py), tự đăng xuất sau
 * 15 phút không thao tác.
 * Operator chỉ thấy số liệu tổng hợp và siêu dữ liệu workspace, không thấy repo hay mã nguồn.
 */
export function OpsLayout({ children }: { children: ReactNode }) {
  const { pathname, navigate } = useRouter();
  const session = useOpsAuth((s) => s.session);
  const logout = useOpsAuth((s) => s.logout);
  const checkExpiry = useOpsAuth((s) => s.checkExpiry);
  const resolvedTheme = useThemeStore((s) => s.resolvedTheme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);
  const [navOpen, setNavOpen] = useState(false);
  const [navCollapsed, toggleNavCollapsed] = useNavCollapsed("ce.ops.navCollapsed");
  const lastActivity = useRef(Date.now());

  useNoIndex();

  useEffect(() => setNavOpen(false), [pathname]);

  useEffect(() => {
    const touch = () => {
      lastActivity.current = Date.now();
    };
    ACTIVITY_EVENTS.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const timer = window.setInterval(() => {
      checkExpiry();
      if (Date.now() - lastActivity.current >= IDLE_LIMIT_MS) {
        logout("idle");
        toast.warn("Đã tự đăng xuất", "Không có thao tác trong 15 phút.");
      }
    }, 30_000);
    return () => {
      ACTIVITY_EVENTS.forEach((e) => window.removeEventListener(e, touch));
      window.clearInterval(timer);
    };
  }, [checkExpiry, logout]);

  if (!session) return null;

  return (
    <div className={`ce-console ce-ops${navCollapsed ? " ce-console--nav-collapsed" : ""}`}>
      <a href="#ops-content" className="skip-link">
        Bỏ qua tới nội dung chính
      </a>
      <header className="ce-console-top">
        <button
          type="button"
          className="ce-console-burger"
          aria-expanded={navOpen}
          aria-controls="ops-nav"
          onClick={() => setNavOpen((v) => !v)}
        >
          <span className="sr-only">Mở menu</span>
          <span aria-hidden="true">☰</span>
        </button>
        <NavCollapseButton
          collapsed={navCollapsed}
          onToggle={toggleNavCollapsed}
          controls="ops-nav"
        />
        <Link to={OPS_PATHS.home} className="ce-console-brand">
          <BrandMark size={22} />
          <span>Operator</span>
        </Link>
        <span className="ce-ops-badge">Chỉ số liệu tổng hợp</span>
        <span className="ce-console-spacer" />
        <button
          type="button"
          className="ce-console-iconbtn"
          onClick={toggleTheme}
          title={resolvedTheme === "dark" ? "Chuyển giao diện sáng" : "Chuyển giao diện tối"}
        >
          {resolvedTheme === "dark" ? <SunIcon size={16} /> : <MoonIcon size={16} />}
        </button>
        <div className="ce-console-user">
          <span className="ce-console-user-text">
            <strong>Operator</strong>
            <span className="site-mono">{session.login}</span>
          </span>
          <button
            type="button"
            className="ce-console-iconbtn"
            onClick={() => {
              logout();
              navigate(OPS_PATHS.login, { replace: true });
            }}
            title="Đăng xuất"
          >
            <LogOutIcon size={16} />
            <span className="sr-only">Đăng xuất</span>
          </button>
        </div>
      </header>

      <nav
        id="ops-nav"
        className={`ce-console-nav${navOpen ? " is-open" : ""}`}
        aria-label="Điều hướng Operator"
      >
        <div className="ce-console-nav-group">
          <p className="ce-console-nav-title">Nền tảng</p>
          {NAV.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className="ce-console-nav-item"
              aria-current={pathname === item.to ? "page" : undefined}
            >
              {item.icon}
              <span>{item.label}</span>
            </Link>
          ))}
        </div>
      </nav>

      <main id="ops-content" className="ce-console-content" tabIndex={-1}>
        {children}
        <ScrollTopButton targetId="ops-content" />
      </main>
    </div>
  );
}
