import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useRouter } from "../../app/router";
import {
  BookOpenIcon,
  BrandMark,
  BuildingIcon,
  ClockIcon,
  FileCodeIcon,
  KeyIcon,
  LayersIcon,
  LogOutIcon,
  MonitorIcon,
  ShieldCheckIcon,
  SunIcon,
  UserIcon,
  UsersIcon,
} from "../../components/ui/Icons";
import { PageLoader } from "../../components/ui/SnowflakeLoader";
import { ThemeMenu } from "../../components/ui/ThemeMenu";
import { toast } from "../../components/ui/Toast";
import { WORKSPACE_ROLE_LABEL, isWorkspaceManager, useAuthStore } from "../auth/authStore";
import { authApi } from "../auth/remoteAuth";
import { useTenantPlan } from "../plan/plan";
import { NotificationBell } from "../notifications/NotificationBell";
import "../../styles/console.css";
import { InConsoleContext } from "./ConsoleContext";
import { CONSOLE_PATHS } from "./consolePaths";
import { EmailVerifyBanner } from "./EmailVerifyBanner";
import { ContractBanner, ContractExpiredScreen, MfaRequiredScreen } from "./EnterpriseGate";
import { ForcedPasswordChange } from "./ForcedPasswordChange";
import { NavCollapseButton, useNavCollapsed } from "./NavCollapse";
import { ScrollTopButton } from "./ScrollTopButton";
import { WorkspaceSwitcher } from "./WorkspaceSwitcher";

/**
 * Khung console: khu vực sau đăng nhập, tách khỏi trang giới thiệu (không header/footer
 * marketing). Luôn được bọc bởi ProtectedRoute trong routes.tsx nên chỉ render khi có phiên.
 *
 * Lớp bảo vệ phía trình duyệt:
 * - tự đăng xuất sau IDLE_LIMIT_MS không thao tác (máy dùng chung);
 * - gắn <meta name="robots" content="noindex"> khi đang ở console;
 * - đăng xuất xong về trang giới thiệu; bộ đệm dữ liệu API được xoá ở App (khi phiên mất).
 * Lưu ý: đây chỉ là bảo vệ ở giao diện. Bảo mật thật cần backend xác thực mọi request.
 */

const IDLE_LIMIT_MS = 30 * 60 * 1000;
const IDLE_CHECK_MS = 30 * 1000;
const ACTIVITY_EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  /** Mục cài đặt khớp theo ?tab= (cùng pathname /console/settings). */
  tab?: string;
  /** Chỉ hiện với admin (route cũng được RequireAdmin chặn). */
  adminOnly?: boolean;
  /** Chỉ hiện ở workspace gói Enterprise. */
  enterpriseOnly?: boolean;
  /** Ẩn khi gói không có kết nối MCP. */
  needsMcp?: boolean;
  /** Ẩn khi workspace chỉ có một người (Starter, Pro): không có gì để quản lý. */
  needsTeam?: boolean;
}

const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "Khám phá",
    items: [
      { to: CONSOLE_PATHS.home, label: "Tổng quan", icon: <LayersIcon size={16} /> },
      { to: CONSOLE_PATHS.repos, label: "Repo & Explorer", icon: <FileCodeIcon size={16} /> },
    ],
  },
  {
    title: "Tài khoản",
    items: [
      { to: CONSOLE_PATHS.settings, label: "Hồ sơ", icon: <UserIcon size={16} />, tab: "profile" },
      {
        to: `${CONSOLE_PATHS.settings}?tab=security`,
        label: "Bảo mật & MFA",
        icon: <ShieldCheckIcon size={16} />,
        tab: "security",
      },
      {
        to: `${CONSOLE_PATHS.settings}?tab=tokens`,
        label: "Kết nối MCP",
        icon: <KeyIcon size={16} />,
        tab: "tokens",
        needsMcp: true,
      },
      { to: CONSOLE_PATHS.appearance, label: "Giao diện", icon: <SunIcon size={16} /> },
    ],
  },
  {
    title: "Workspace",
    items: [
      {
        to: CONSOLE_PATHS.workspace,
        label: "Cài đặt workspace",
        icon: <LayersIcon size={16} />,
      },
      {
        to: CONSOLE_PATHS.members,
        label: "Thành viên & quyền repo",
        icon: <UsersIcon size={16} />,
        adminOnly: true,
        needsTeam: true,
      },
      {
        to: CONSOLE_PATHS.access,
        label: "Nhóm & quyền repo",
        icon: <ShieldCheckIcon size={16} />,
        adminOnly: true,
        enterpriseOnly: true,
      },
      {
        to: CONSOLE_PATHS.audit,
        label: "Nhật ký hoạt động",
        icon: <ClockIcon size={16} />,
        adminOnly: true,
      },
      {
        to: CONSOLE_PATHS.loginIps,
        label: "IP đăng nhập",
        icon: <MonitorIcon size={16} />,
        adminOnly: true,
        enterpriseOnly: true,
      },
      {
        to: `${CONSOLE_PATHS.settings}?tab=billing`,
        label: "Workspace & gói",
        icon: <BuildingIcon size={16} />,
        tab: "billing",
      },
    ],
  },
];

function useIdleLogout(onIdle: () => void) {
  const lastActivity = useRef(Date.now());
  useEffect(() => {
    const touch = () => {
      lastActivity.current = Date.now();
    };
    ACTIVITY_EVENTS.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const timer = window.setInterval(() => {
      if (Date.now() - lastActivity.current >= IDLE_LIMIT_MS) onIdle();
    }, IDLE_CHECK_MS);
    return () => {
      ACTIVITY_EVENTS.forEach((e) => window.removeEventListener(e, touch));
      window.clearInterval(timer);
    };
  }, [onIdle]);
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

export function ConsoleLayout({
  children,
  bare = false,
}: {
  children: ReactNode;
  /** true: nội dung tự có <main> và tự chiếm hết chiều cao (Explorer). */
  bare?: boolean;
}) {
  const { pathname, search, navigate } = useRouter();
  const session = useAuthStore((s) => s.session);
  const logout = useAuthStore((s) => s.logout);
  const [navOpen, setNavOpen] = useState(false);
  const [navCollapsed, toggleNavCollapsed] = useNavCollapsed("ce.console.navCollapsed");

  const handleLogoutRef = useRef(() => {});
  handleLogoutRef.current = () => {
    logout();
    navigate("/", { replace: true });
  };
  const idleLogoutRef = useRef(() => {
    logout();
    toast.warn("Đã tự đăng xuất", "Không có thao tác trong 30 phút. Vui lòng đăng nhập lại.");
  });

  useIdleLogout(idleLogoutRef.current);
  useNoIndex();

  useEffect(() => {
    setNavOpen(false);
  }, [pathname, search]);

  // Tài khoản công ty đang dùng mật khẩu tạm: backend chặn API workspace, nên thay nội dung
  // bằng màn đặt mật khẩu mới thay vì để các trang báo lỗi 403.
  const isAdmin = isWorkspaceManager(session?.workspaceRole);
  const flags = useQuery({
    queryKey: ["me", "flags", session?.userId, session?.tenantId],
    queryFn: authApi.meFlags,
    enabled: session !== null,
    staleTime: 0,
  });
  const forcePassword = flags.data?.must_change_password === true;
  const contractState = flags.data?.contract_state ?? null;
  const contractEndsAt = flags.data?.contract_ends_at ?? null;
  const forceMfa = flags.data?.mfa_setup_required === true;
  // Vừa bật MFA trên màn bắt buộc: giữ màn đó (và bộ mã khôi phục chỉ hiện một lần) tới khi
  // người dùng bấm "Xong", dù cờ tải lại (ví dụ khi quay lại tab) đã báo không cần MFA nữa.
  const [mfaFinishing, setMfaFinishing] = useState(false);
  // Workspace đang bị chặn (hoặc chưa biết): không gọi API workspace, backend sẽ trả 403.
  const locked = flags.data === undefined || forcePassword || contractState === "expired"
    || forceMfa || mfaFinishing;
  const plan = useTenantPlan(!locked).data;
  const planId = plan?.plan;
  // Workspace một người và không còn ai để gỡ (Starter, Pro): trang Thành viên chỉ có thể trống.
  // Workspace hạ gói còn thành viên cũ (seats_used > 1) vẫn thấy để gỡ bớt.
  const soloWorkspace = plan !== undefined && plan.max_members === 1 && plan.seats_used <= 1;
  // Chưa biết loại tài khoản (đang tải) thì ẩn luôn, tránh chớp banner với tài khoản công ty.
  const hideVerify = flags.data === undefined || flags.data.account_kind === "managed";
  // Chưa biết cờ chính sách (đang tải hoặc lỗi) thì chưa hiện nội dung workspace: render sớm sẽ
  // lộ giao diện cho tài khoản đang bị buộc đổi mật khẩu, bật MFA hay hợp đồng hết hạn. Backend
  // vẫn chặn API; đây là phần giao diện.
  let content: ReactNode = children;
  if (flags.data === undefined) {
    content = flags.isError ? (
      <div className="ce-console-page" role="alert">
        <p>Không tải được trạng thái tài khoản.</p>
        <button type="button" className="ce-btn" onClick={() => void flags.refetch()}>
          Thử lại
        </button>
      </div>
    ) : (
      <PageLoader label="Đang kiểm tra tài khoản…" />
    );
  } else if (forcePassword) {
    content = <ForcedPasswordChange onDone={() => void flags.refetch()} />;
  } else if (contractState === "expired") {
    content = <ContractExpiredScreen endsAt={contractEndsAt} />;
  } else if (forceMfa || mfaFinishing) {
    content = (
      <MfaRequiredScreen
        onEnabled={() => setMfaFinishing(true)}
        onDone={() => {
          setMfaFinishing(false);
          void flags.refetch();
        }}
      />
    );
  } else if (contractState === "expiring" || contractState === "grace") {
    content = (
      <>
        <ContractBanner state={contractState} endsAt={contractEndsAt} />
        {children}
      </>
    );
  }

  if (!session) return null;

  const activeTab = new URLSearchParams(search).get("tab") ?? "profile";
  const isActive = (item: NavItem) => {
    const target = item.to.split("?")[0];
    if (item.tab) return pathname === target && activeTab === item.tab;
    if (target === CONSOLE_PATHS.home) return pathname === target;
    return pathname === target || pathname.startsWith(`${target}/`);
  };

  return (
    <InConsoleContext.Provider value>
      <div
        className={`ce-console${bare ? " ce-console--bare" : ""}${
          navCollapsed ? " ce-console--nav-collapsed" : ""
        }`}
      >
        <a href="#console-content" className="skip-link">
          Bỏ qua tới nội dung chính
        </a>

        <header className="ce-console-top">
          <button
            type="button"
            className="ce-console-burger"
            aria-expanded={navOpen}
            aria-controls="console-nav"
            onClick={() => setNavOpen((v) => !v)}
          >
            <span className="sr-only">Mở menu</span>
            <span aria-hidden="true">☰</span>
          </button>

          <NavCollapseButton
            collapsed={navCollapsed}
            onToggle={toggleNavCollapsed}
            controls="console-nav"
          />

          <Link to={CONSOLE_PATHS.home} className="ce-console-brand">
            <BrandMark size={22} />
            <span>Console</span>
          </Link>

          <WorkspaceSwitcher />

          <span className="ce-console-spacer" />

          <Link to="/docs" className="ce-console-toplink">
            <BookOpenIcon size={15} />
            <span>Tài liệu</span>
          </Link>
          <NotificationBell />
          <ThemeMenu className="ce-console-iconbtn" size={16} showLabel />

          <div className="ce-console-user">
            <span className="ce-console-user-text">
              <strong>{session.name}</strong>
              <span>
                {session.workspaceRole ? WORKSPACE_ROLE_LABEL[session.workspaceRole] : "Chưa có workspace"}
              </span>
            </span>
            <button
              type="button"
              className="ce-console-iconbtn"
              onClick={() => handleLogoutRef.current()}
              title="Đăng xuất"
            >
              <LogOutIcon size={16} />
              <span className="sr-only">Đăng xuất</span>
            </button>
          </div>
        </header>

        <nav
          id="console-nav"
          className={`ce-console-nav${navOpen ? " is-open" : ""}`}
          aria-label="Điều hướng console"
        >
          {/* Đang bị chặn (đổi mật khẩu tạm, bật MFA, hợp đồng hết hạn): không cho chuyển trang,
              chỉ còn nút đăng xuất và trang giới thiệu. */}
          {locked ? null : NAV_GROUPS.map((group) => (
            <div key={group.title} className="ce-console-nav-group">
              <p className="ce-console-nav-title">{group.title}</p>
              {group.items
                .filter((item) => !item.adminOnly || isAdmin)
                .filter((item) => !item.enterpriseOnly || planId === "enterprise")
                .filter((item) => !item.needsMcp || plan?.mcp_enabled !== false)
                .filter((item) => !item.needsTeam || !soloWorkspace)
                .map((item) => (
                <Link
                  key={item.label}
                  to={item.to}
                  className="ce-console-nav-item"
                  aria-current={isActive(item) ? "page" : undefined}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </Link>
              ))}
            </div>
          ))}

          <div className="ce-console-nav-foot">
            <Link to="/" className="ce-console-nav-item ce-console-nav-item--muted">
              <span>← Trang giới thiệu</span>
            </Link>
          </div>
        </nav>

        {bare ? (
          <div id="console-content" className="ce-console-content ce-console-content--bare">
            <EmailVerifyBanner hidden={hideVerify} />
            {content}
          </div>
        ) : (
          <main id="console-content" className="ce-console-content" tabIndex={-1}>
            <EmailVerifyBanner hidden={hideVerify} />
            {content}
            <ScrollTopButton targetId="console-content" />
          </main>
        )}
      </div>
    </InConsoleContext.Provider>
  );
}
