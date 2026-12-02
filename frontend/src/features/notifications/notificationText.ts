import { WORKSPACE_ROLE_LABEL, type WorkspaceRole } from "../auth/authStore";
import type { AppNotification, NotificationKind } from "../auth/remoteAuth";
import { CONSOLE_PATHS } from "../console/consolePaths";

/**
 * Dựng câu hiển thị cho thông báo từ `kind` và `params` (backend không lưu câu chữ, xem
 * notifications/service.py). Loại chưa biết vẫn hiện được bằng câu chung, để bản frontend
 * cũ không vỡ khi backend thêm loại mới.
 */

export type NotificationTone = "info" | "warn" | "security";

export interface NotificationView {
  title: string;
  detail: string | null;
  /** Trang liên quan trong console; null khi không có chỗ nào để mở. */
  link: string | null;
  /** Link là trang của một workspace: cần chuyển sang workspace của thông báo trước. */
  workspaceLink: boolean;
  tone: NotificationTone;
}

const SECURITY_PATH = `${CONSOLE_PATHS.settings}?tab=security`;

const REPO_ROLE_LABEL: Record<string, string> = { viewer: "Xem", maintainer: "Xem + quét lại" };

function str(v: unknown): string {
  return typeof v === "string" ? v : v == null ? "" : String(v);
}

function role(v: unknown): string {
  const s = str(v);
  return WORKSPACE_ROLE_LABEL[s as WorkspaceRole] ?? s;
}

function plan(v: unknown): string {
  const s = str(v);
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
}

/** "bởi <tên>" khi biết người làm (Operator và hệ thống không có tên). */
function by(p: Record<string, unknown>): string {
  return p.actor ? ` bởi ${str(p.actor)}` : "";
}

export function describeNotification(n: AppNotification): NotificationView {
  const p = n.params;
  const view = (
    title: string,
    detail: string | null,
    link: string | null,
    tone: NotificationTone = "info",
    workspaceLink = link !== null && link !== SECURITY_PATH,
  ): NotificationView => ({ title, detail, link, workspaceLink, tone });

  switch (n.kind as NotificationKind) {
    case "member.role_changed":
      return view("Vai trò của bạn đã thay đổi", `${role(p.from)} → ${role(p.to)}${by(p)}`,
        CONSOLE_PATHS.home);
    case "member.deactivated":
      return view("Bạn đã bị tạm khoá trong workspace", by(p).trim() || null, null, "warn");
    case "member.reactivated":
      return view("Bạn đã được mở khoá trong workspace", by(p).trim() || null,
        CONSOLE_PATHS.home);
    case "member.removed":
      return view("Bạn đã bị gỡ khỏi workspace", by(p).trim() || null, null, "warn");
    case "repo.access_granted": {
      const r = REPO_ROLE_LABEL[str(p.role)] ?? str(p.role);
      return view(`Bạn được cấp quyền repo ${str(p.name)}`, `Quyền: ${r}${by(p)}`,
        CONSOLE_PATHS.repos);
    }
    case "invite.accepted":
      return view(`${str(p.email)} đã nhận lời mời`, `Vai trò: ${role(p.role)}`,
        CONSOLE_PATHS.members);
    case "billing.plan_request_approved":
      return view("Yêu cầu nâng gói đã được duyệt", `Gói hiện tại: ${plan(p.to)}`,
        CONSOLE_PATHS.billing);
    case "billing.plan_request_rejected":
      return view("Yêu cầu nâng gói bị từ chối",
        p.note ? `Gói ${plan(p.to)} · ${str(p.note)}` : `Gói ${plan(p.to)}`,
        CONSOLE_PATHS.billing, "warn");
    case "workspace.plan_expired":
      return view("Gói đã hết hạn", `${plan(p.from)} → ${plan(p.to)}. Gia hạn để dùng lại.`,
        CONSOLE_PATHS.billing, "warn");
    case "account.password_changed":
      return view("Mật khẩu của bạn vừa được đổi",
        "Nếu không phải bạn, hãy đặt lại mật khẩu ngay.", SECURITY_PATH, "security");
    case "account.password_reset":
      return view("Mật khẩu của bạn vừa được đặt lại qua email",
        "Nếu không phải bạn, hãy đặt lại mật khẩu ngay.", SECURITY_PATH, "security");
    case "account.mfa_enabled":
      return view("Đã bật xác thực 2 lớp", null, SECURITY_PATH, "security");
    case "account.mfa_disabled":
      return view("Đã tắt xác thực 2 lớp", "Nếu không phải bạn, hãy đổi mật khẩu và bật lại.",
        SECURITY_PATH, "security");
    case "account.mfa_recovery_used":
      return view("Mã khôi phục vừa được dùng để đăng nhập",
        "Mỗi mã chỉ dùng một lần. Nếu không phải bạn, hãy đổi mật khẩu.", SECURITY_PATH,
        "security");
    default:
      return view("Thông báo mới", null, null);
  }
}

const RELATIVE = new Intl.RelativeTimeFormat("vi-VN", { numeric: "auto" });
const ABSOLUTE = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

/** "5 phút trước", "hôm qua"...; quá 7 ngày thì hiện ngày giờ. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const t = new Date(iso).getTime();
  const sec = Math.round((t - now) / 1000);
  const abs = Math.abs(sec);
  if (abs < 60) return "vừa xong";
  if (abs < 3600) return RELATIVE.format(Math.round(sec / 60), "minute");
  if (abs < 86_400) return RELATIVE.format(Math.round(sec / 3600), "hour");
  if (abs < 7 * 86_400) return RELATIVE.format(Math.round(sec / 86_400), "day");
  return ABSOLUTE.format(new Date(t));
}
