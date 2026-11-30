import { create } from "zustand";
import { recordAudit } from "./auditLog";

/**
 * Đăng nhập Operator (chủ nền tảng), tách hoàn toàn khỏi tài khoản của công ty (authStore).
 *
 * Mọi kiểm tra nằm ở backend (ops/operator_auth.py): tên đăng nhập, mật khẩu và mã 6 số từ
 * ứng dụng Authenticator (MFA bắt buộc). Backend cấp cookie HttpOnly `cbx_ops` chỉ gửi tới
 * /api/ops; trình duyệt không giữ mật khẩu, bản băm hay secret nào. Phiên hết hạn sau 15 phút
 * không thao tác hoặc tối đa 8 giờ (backend kiểm tra; giao diện chỉ nhắc và chuyển trang).
 */

interface OpsSession {
  login: string;
  /** Thời điểm hết hạn tối đa (ISO). */
  expiresAt: string;
}

/** unknown: chưa hỏi backend; unconfigured: máy chủ chưa đặt tài khoản Operator. */
export type OpsStatus = "unknown" | "checking" | "ready" | "unconfigured" | "offline";

interface SessionOut {
  login: string;
  expires_at: string;
  idle_timeout_seconds: number;
}

export type OpsLoginResult = { ok: true } | { ok: false; error: string };

async function readError(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // body không phải JSON
  }
  return res.statusText;
}

function toSession(out: SessionOut): OpsSession {
  return { login: out.login, expiresAt: out.expires_at };
}

interface OpsAuthState {
  session: OpsSession | null;
  status: OpsStatus;
  /** Hỏi backend phiên hiện tại (khi mở khu Operator). */
  check: () => Promise<void>;
  login: (login: string, password: string, code: string) => Promise<OpsLoginResult>;
  logout: (reason?: "manual" | "idle" | "expired") => void;
  /** Backend báo phiên đã hết (401): bỏ phiên trên giao diện. */
  expire: () => void;
  /** Hết phiên khi quá thời gian tối đa (gọi định kỳ từ layout). */
  checkExpiry: () => void;
}

export const useOpsAuth = create<OpsAuthState>((set, get) => ({
  session: null,
  status: "unknown",

  check: async () => {
    if (get().status === "checking") return;
    set({ status: "checking" });
    try {
      const res = await fetch("/api/ops/session", { headers: { Accept: "application/json" } });
      if (res.status === 404) {
        set({ session: null, status: "unconfigured" });
        return;
      }
      if (!res.ok) {
        set({ session: null, status: "ready" });
        return;
      }
      set({ session: toSession((await res.json()) as SessionOut), status: "ready" });
    } catch {
      set({ session: null, status: "offline" });
    }
  },

  login: async (loginInput, password, code) => {
    let res: Response;
    try {
      res = await fetch("/api/ops/session", {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ login: loginInput.trim(), password, code: code.trim() }),
      });
    } catch {
      return { ok: false, error: "Không kết nối được máy chủ." };
    }
    if (res.ok) {
      set({ session: toSession((await res.json()) as SessionOut), status: "ready" });
      recordAudit("login", "Operator đăng nhập (mật khẩu + mã xác thực)");
      return { ok: true };
    }
    if (res.status === 404) {
      set({ status: "unconfigured" });
      return { ok: false, error: "Máy chủ chưa cấu hình tài khoản Operator." };
    }
    if (res.status === 429) {
      recordAudit("login_locked", "Đăng nhập Operator bị tạm khoá do sai nhiều lần");
      return { ok: false, error: "Sai quá nhiều lần. Đăng nhập tạm khoá, thử lại sau ít phút." };
    }
    if (res.status === 401) {
      recordAudit("login_failed", "Đăng nhập Operator thất bại");
      return { ok: false, error: "Tên đăng nhập, mật khẩu hoặc mã xác thực không đúng." };
    }
    if (res.status >= 500) return { ok: false, error: "Máy chủ đang lỗi. Thử lại sau." };
    return { ok: false, error: await readError(res) };
  },

  logout: (reason = "manual") => {
    if (!get().session) return;
    set({ session: null });
    // Thu hồi phiên ở backend; lỗi mạng thì phiên vẫn tự hết hạn sau 15 phút.
    void fetch("/api/ops/session", { method: "DELETE" }).catch(() => undefined);
    recordAudit(
      reason === "idle" ? "idle_logout" : "logout",
      reason === "idle"
        ? "Tự đăng xuất do không thao tác"
        : reason === "expired"
          ? "Hết thời gian phiên"
          : "Operator đăng xuất",
    );
  },

  expire: () => {
    if (!get().session) return;
    set({ session: null });
    recordAudit("logout", "Phiên Operator hết hạn ở máy chủ");
  },

  checkExpiry: () => {
    const s = get().session;
    if (s && Date.now() >= Date.parse(s.expiresAt)) get().logout("expired");
  },
}));
