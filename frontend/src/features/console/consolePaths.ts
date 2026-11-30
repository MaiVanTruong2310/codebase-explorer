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
  /** Nhật ký hoạt động của workspace (owner/admin). */
  audit: "/console/audit",
  /** IP đăng nhập của thành viên, theo từng người (owner/admin, workspace công ty). */
  loginIps: "/console/login-ips",
  /** Cài đặt workspace đang chọn: tên, rời, xoá (như Organization settings của Supabase). */
  workspace: "/console/workspace",
  newWorkspace: "/console/workspaces/new",
} as const;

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
export function resolvePostAuthTarget(rawReturnTo: string | null): string {
  const safe = sanitizeReturnTo(rawReturnTo, CONSOLE_PATHS.home);
  const [pathPart] = safe.split(/[?#]/);
  const pathOnly = (pathPart || "/").replace(/\/+$/, "") || "/";
  if (AUTH_PATHS.has(pathOnly)) return CONSOLE_PATHS.home;
  const legacy = LEGACY_TARGETS[pathOnly];
  if (legacy) return `${legacy}${safe.slice(pathPart.length)}`;
  return safe;
}
