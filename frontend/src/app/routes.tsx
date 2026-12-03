import type { AppRoute } from "./router";
import { Navigate, ProtectedRoute } from "./router";
import { ConsoleAppearancePage } from "../features/console/ConsoleAppearancePage";
import { ConsoleAuditPage } from "../features/console/ConsoleAuditPage";
import { ConsoleAccessPage } from "../features/console/ConsoleAccessPage";
import { ConsoleLoginIpsPage } from "../features/console/ConsoleLoginIpsPage";
import { ConsoleHomePage } from "../features/console/ConsoleHomePage";
import { ConsoleLayout } from "../features/console/ConsoleLayout";
import { ConsoleMembersPage } from "../features/console/ConsoleMembersPage";
import { RequireAdmin } from "../features/console/RequireAdmin";
import { ConsoleNotFound } from "../features/console/ConsoleNotFound";
import { ConsoleReposPage } from "../features/console/ConsoleReposPage";
import { NewWorkspacePage, WorkspaceSettingsPage } from "../features/console/WorkspacePages";
import { ResetPasswordPage } from "../pages/forgot-password/ResetPasswordPage";
import { VerifyEmailPage } from "../pages/forgot-password/VerifyEmailPage";
import { InvitePage } from "../pages/invite/InvitePage";
import { CONSOLE_PATHS } from "../features/console/consolePaths";
import { OpsAuditPage } from "../features/ops/OpsAuditPage";
import { OpsDashboardPage } from "../features/ops/OpsDashboardPage";
import { OPS_PATHS, OpsLayout, RequireOperator } from "../features/ops/OpsLayout";
import { OpsLoginPage } from "../features/ops/OpsLoginPage";
import { OpsMaintenancePage } from "../features/ops/OpsMaintenancePage";
import { OpsCompaniesPage } from "../features/ops/OpsCompaniesPage";
import { OpsLeadsPage } from "../features/ops/OpsLeadsPage";
import { OpsPlanRequestsPage } from "../features/ops/OpsPlanRequestsPage";
import { BillingPage } from "../features/billing/BillingPage";
import { MAINTENANCE_PATH } from "../features/maintenance/maintenance";
import { MaintenancePage } from "../pages/maintenance/MaintenancePage";
import { OpsPricingPage } from "../features/ops/OpsPricingPage";
import { OpsTenantsPage } from "../features/ops/OpsTenantsPage";
import { ChangelogPage } from "../pages/changelog/ChangelogPage";
import { ContactPage } from "../pages/contact/ContactPage";
import { DocsPage } from "../pages/docs/DocsPage";
import { ErrorPage } from "../pages/errors/ErrorPage";
import { ForgotPasswordPage } from "../pages/forgot-password/ForgotPasswordPage";
import { HomePage } from "../pages/home/HomePage";
import { LegalPage } from "../pages/legal/LegalPage";
import { LoginPage } from "../pages/login/LoginPage";
import { PricingPage } from "../pages/pricing/PricingPage";
import { ProfilePage } from "../pages/profile/ProfilePage";
import { RegisterPage } from "../pages/register/RegisterPage";
import { SecurityPage } from "../pages/security/SecurityPage";
import { WelcomePage } from "../pages/welcome/WelcomePage";

/** Bảng ánh xạ 1:1 toàn bộ 14 nhóm / 15+ URL patterns khớp tài liệu R1. */
export const APP_ROUTES: AppRoute[] = [
  {
    path: "/",
    title: "Codebase Explorer — Sửa một hàm, biết ngay thứ gì sẽ vỡ",
    element: <HomePage />,
  },
  {
    path: "/login",
    title: "Đăng nhập — Codebase Explorer",
    element: <LoginPage />,
  },
  {
    path: "/register",
    title: "Đăng ký Workspace — Codebase Explorer",
    element: <RegisterPage />,
  },
  {
    // Link trong thư đặt lại mật khẩu (backend auth/email_flow.py).
    path: "/reset-password",
    title: "Đặt mật khẩu mới — Codebase Explorer",
    element: <ResetPasswordPage />,
  },
  {
    // Link trong thư xác minh email; không cần đăng nhập.
    path: "/verify-email",
    title: "Xác minh email — Codebase Explorer",
    element: <VerifyEmailPage />,
  },
  {
    // Nhận lời mời vào workspace; trang tự kiểm tra phiên (đã đăng nhập hay chưa).
    path: "/invite/:token",
    title: "Lời mời vào workspace — Codebase Explorer",
    element: <InvitePage />,
  },
  {
    // Hoàn tất hồ sơ sau lần đầu đăng nhập bằng GitHub/Google; trang tự kiểm tra phiên.
    path: "/welcome",
    title: "Hoàn tất hồ sơ — Codebase Explorer",
    element: <WelcomePage />,
  },
  {
    path: "/forgot-password",
    title: "Khôi phục mật khẩu — Codebase Explorer",
    element: <ForgotPasswordPage />,
  },
  {
    // Đường dẫn cũ: chuyển sang cài đặt trong console, giữ ?tab=.
    path: "/profile",
    title: "Cài đặt — Codebase Explorer Console",
    element: <Navigate to={CONSOLE_PATHS.settings} keepQuery />,
  },
  {
    path: "/pricing",
    title: "Bảng giá — Codebase Explorer",
    element: <PricingPage />,
  },
  {
    path: "/docs",
    title: "Tài liệu Kỹ thuật — Codebase Explorer",
    element: <DocsPage />,
  },
  {
    path: "/docs/:slug",
    title: "Tài liệu Kỹ thuật — Codebase Explorer",
    element: <DocsPage />,
  },
  {
    path: "/security",
    title: "Bảo mật — Codebase Explorer",
    element: <SecurityPage />,
  },
  {
    path: "/changelog",
    title: "Cập nhật & Trạng thái — Codebase Explorer",
    element: <ChangelogPage />,
  },
  {
    path: "/contact",
    title: "Liên hệ tư vấn — Codebase Explorer",
    element: <ContactPage />,
  },
  {
    path: "/legal",
    title: "Điều khoản & Chính sách — Codebase Explorer",
    element: <LegalPage />,
  },
  // ---------------- Console: khu vực sau đăng nhập ----------------
  // Mọi route /console* đều nằm sau ProtectedRoute (kể cả đường dẫn con không tồn tại),
  // nên khách chưa đăng nhập không thấy được cấu trúc bên trong.
  {
    path: CONSOLE_PATHS.home,
    title: "Tổng quan — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <ConsoleHomePage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.repos,
    title: "Repo & Explorer — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout bare>
          <ConsoleReposPage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.settings,
    title: "Cài đặt — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <ProfilePage embedded />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    // Chỉ admin: RequireAdmin kiểm tra vai trò hiện tại trong hồ sơ người dùng.
    path: CONSOLE_PATHS.members,
    title: "Thành viên & quyền — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <RequireAdmin>
            <ConsoleMembersPage />
          </RequireAdmin>
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.appearance,
    title: "Giao diện — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <ConsoleAppearancePage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.audit,
    title: "Nhật ký hoạt động — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <RequireAdmin>
            <ConsoleAuditPage />
          </RequireAdmin>
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.access,
    title: "Nhóm & quyền repo — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <RequireAdmin>
            <ConsoleAccessPage />
          </RequireAdmin>
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.loginIps,
    title: "IP đăng nhập — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <RequireAdmin>
            <ConsoleLoginIpsPage />
          </RequireAdmin>
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.workspace,
    title: "Cài đặt workspace — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <WorkspaceSettingsPage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.newWorkspace,
    title: "Tạo workspace — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <NewWorkspacePage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: CONSOLE_PATHS.billing,
    title: "Nâng gói — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <BillingPage />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  {
    path: `${CONSOLE_PATHS.home}/*`,
    title: "Không tìm thấy — Codebase Explorer Console",
    element: (
      <ProtectedRoute>
        <ConsoleLayout>
          <ConsoleNotFound />
        </ConsoleLayout>
      </ProtectedRoute>
    ),
  },
  // ---------------- Operator: chủ nền tảng, phiên riêng (opsAuth) ----------------
  // Không có liên kết từ trang giới thiệu hay console; chỉ thấy số liệu tổng hợp.
  {
    path: OPS_PATHS.login,
    title: "Operator — Codebase Explorer",
    element: <OpsLoginPage />,
  },
  {
    path: OPS_PATHS.home,
    title: "Tổng quan — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsDashboardPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.tenants,
    title: "Công ty — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsTenantsPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.leads,
    title: "Yêu cầu tư vấn — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsLeadsPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.companies,
    title: "Công ty Enterprise — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsCompaniesPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.pricing,
    title: "Bảng giá — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsPricingPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.planRequests,
    title: "Duyệt nâng gói — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsPlanRequestsPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.audit,
    title: "Nhật ký — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsAuditPage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: OPS_PATHS.maintenance,
    title: "Bảo trì — Operator",
    element: (
      <RequireOperator>
        <OpsLayout>
          <OpsMaintenancePage />
        </OpsLayout>
      </RequireOperator>
    ),
  },
  {
    path: MAINTENANCE_PATH,
    title: "Đang bảo trì — Codebase Explorer",
    element: <MaintenancePage />,
  },
  {
    path: `${OPS_PATHS.home}/*`,
    title: "Operator",
    element: (
      <RequireOperator>
        <Navigate to={OPS_PATHS.home} />
      </RequireOperator>
    ),
  },
  {
    path: "/403",
    title: "403 Không có quyền truy cập — Codebase Explorer",
    element: <ErrorPage code={403} />,
  },
  {
    path: "/404",
    title: "404 Không tìm thấy — Codebase Explorer",
    element: <ErrorPage code={404} />,
  },
  {
    path: "/500",
    title: "500 Lỗi hệ thống — Codebase Explorer",
    element: <ErrorPage code={500} />,
  },
  {
    path: "*",
    title: "404 Không tìm thấy — Codebase Explorer",
    element: <ErrorPage code={404} />,
  },
];
