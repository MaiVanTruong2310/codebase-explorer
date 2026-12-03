import { sanitizeReturnTo } from "../auth/authStore";

/**
 * Đường dẫn của console (khu vực sau đăng nhập) và chính sách chuyển hướng sau khi đăng
 * nhập / đăng ký. Mọi nơi cần "đi tiếp đâu sau khi đăng nhập" dùng resolvePostAuthTarget
 * để giữ một quy tắc duy nhất.
 */
export const CONSOLE_PATHS = {
  home: "/console",
  repos: "/console/repos",
  settings: "/console/settings",
  members: "/console/members",
  /** Chọn giao diện (bộ màu) và xem trước. */
  appearance: "/console/appearance",
  /** Nhật ký hoạt động của workspace (owner/admin). */
  audit: "/console/audit",
  /** Nhóm thành viên và ma trận quyền repo (owner/admin, workspace Enterprise). */
  access: "/console/access",
  /** IP đăng nhập của thành viên, theo từng người (owner/admin, workspace công ty). */
  loginIps: "/console/login-ips",
  /** Cài đặt workspace đang chọn: tên, rời, xoá (như Organization settings của Supabase). */
  workspace: "/console/workspace",
  newWorkspace: "/console/workspaces/new",
  /** Nâng gói bằng chuyển khoản VietQR, chờ Operator duyệt (owner). */
  billing: "/console/billing",
} as const;

/** Đường tới trang nâng gói, chọn sẵn gói / chu kỳ / số seat. */
export function billingPath(plan?: string, cycle?: string, seats?: number): string {
  const q = new URLSearchParams();
  if (plan) q.set("plan", plan);
  if (cycle) q.set("cycle", cycle);
  if (seats) q.set("seats", String(seats));
  const s = q.toString();
  return s ? `${CONSOLE_PATHS.billing}?${s}` : CONSOLE_PATHS.billing;
}

/** Trang xác thực: không bao giờ quay lại đây sau khi đăng nhập (tránh vòng lặp). */
const AUTH_PATHS = new Set([
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
  "/welcome",
]);

/** Đường dẫn cũ trước khi có console, đổi sang chỗ tương ứng trong console. */
const LEGACY_TARGETS: Record<string, string> = {
  "/profile": CONSOLE_PATHS.settings,
};

/**
 * Đích sau khi đăng nhập / đăng ký thành công.
 * - `returnTo` đi qua sanitizeReturnTo: chỉ nhận đường dẫn nội bộ, chặn `//host`, `\\`,
 *   URL tuyệt đối và ký tự điều khiển (chống open redirect).
 * - Không quay lại trang xác thực; đường dẫn cũ (/profile) đổi sang console.
 * - Mặc định vào trang chủ console.
 */
/**
 * Trang đích sau đăng nhập, đăng ký hoặc hoàn tất hồ sơ. Owner/admin của workspace chưa kết
 * nối GitHub (backend `MeOut.github_connect_required`) được đưa thẳng tới trang Repo, nơi
 * bước "Kết nối nguồn code" thay cho ô thêm repo (docs/design/github-private-repos-plan.md).
 */
export function withGitHubConnectStep(
  me: { github_connect_required?: boolean } | null | undefined,
  target: string,
): string {
  return me?.github_connect_required ? CONSOLE_PATHS.repos : target;
}

export function resolvePostAuthTarget(rawReturnTo: string | null): string {
  const safe = sanitizeReturnTo(rawReturnTo, CONSOLE_PATHS.home);
  const [pathPart] = safe.split(/[?#]/);
  const pathOnly = (pathPart || "/").replace(/\/+$/, "") || "/";
  if (AUTH_PATHS.has(pathOnly)) return CONSOLE_PATHS.home;
  const legacy = LEGACY_TARGETS[pathOnly];
  if (legacy) return `${legacy}${safe.slice(pathPart.length)}`;
  return safe;
}
