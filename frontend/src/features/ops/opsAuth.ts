import { create } from "zustand";
import { recordAudit } from "./auditLog";

/**
 * Xác thực Operator (chủ nền tảng), tách hoàn toàn khỏi tài khoản của công ty (authStore).
 *
 * - Chỉ có một tài khoản. Thông tin đăng nhập đọc từ biến môi trường của frontend/.env.local
 *   (không commit): VITE_OPS_LOGIN, VITE_OPS_SALT, VITE_OPS_HASH, VITE_OPS_ITERATIONS.
 *   Chỉ lưu bản băm PBKDF2-SHA256; mật khẩu gốc không có trong code hay trong file nào.
 * - Phiên lưu ở sessionStorage: đóng tab là hết phiên; tối đa SESSION_MAX_MS.
 * - Sai MAX_FAILED lần liên tiếp thì khoá LOCK_MS.
 *
 * Giới hạn: đây là kiểm tra phía trình duyệt của bản Beta (bản băm nằm trong bundle). Bảo mật
 * thật cần backend: bảng platform_operators, phiên phía server, WebAuthn, user DB chỉ đọc view.
 */

const KEY_SESSION = "ce.ops.session";
const KEY_LOCK = "ce.ops.lock";
const SESSION_MAX_MS = 8 * 60 * 60 * 1000;
const MAX_FAILED = 5;
const LOCK_MS = 5 * 60 * 1000;

interface OpsSession {
  login: string;
  startedAt: number;
}

interface LockState {
  failed: number;
  lockedUntil: number;
}

const env = import.meta.env as Record<string, string | undefined>;
const CONFIG = {
  login: (env.VITE_OPS_LOGIN ?? "").trim().toLowerCase(),
  salt: env.VITE_OPS_SALT ?? "",
  hash: (env.VITE_OPS_HASH ?? "").toLowerCase(),
  iterations: Number(env.VITE_OPS_ITERATIONS ?? "0"),
};

/** false nếu chưa cấu hình tài khoản Operator (thiếu biến môi trường). */
export const OPS_CONFIGURED =
  CONFIG.login !== "" && /^[0-9a-f]{32,}$/.test(CONFIG.salt) && /^[0-9a-f]{64}$/.test(CONFIG.hash) &&
  CONFIG.iterations >= 100_000;

function hexToBytes(hex: string): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(new ArrayBuffer(hex.length / 2));
  for (let i = 0; i < out.length; i += 1) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out;
}

function bytesToHex(bytes: ArrayBuffer): string {
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** So sánh thời gian không đổi, tránh lộ độ dài phần khớp qua thời gian chạy. */
function safeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function pbkdf2Hex(password: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: hexToBytes(CONFIG.salt), iterations: CONFIG.iterations },
    key,
    256,
  );
  return bytesToHex(bits);
}

function readSession(): OpsSession | null {
  try {
    const raw = window.sessionStorage.getItem(KEY_SESSION);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as OpsSession;
    if (
      typeof parsed?.login !== "string" ||
      typeof parsed.startedAt !== "number" ||
      parsed.login !== CONFIG.login ||
      Date.now() - parsed.startedAt > SESSION_MAX_MS
    ) {
      window.sessionStorage.removeItem(KEY_SESSION);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function readLock(): LockState {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(KEY_LOCK) ?? "null") as LockState | null;
    if (parsed && typeof parsed.failed === "number" && typeof parsed.lockedUntil === "number") {
      return parsed;
    }
  } catch {
    // dữ liệu hỏng: coi như chưa khoá
  }
  return { failed: 0, lockedUntil: 0 };
}

function writeLock(lock: LockState): void {
  try {
    window.localStorage.setItem(KEY_LOCK, JSON.stringify(lock));
  } catch {
    // bỏ qua
  }
}

export type OpsLoginResult =
  | { ok: true }
  | { ok: false; error: string; lockedUntil?: number };

interface OpsAuthState {
  session: OpsSession | null;
  login: (login: string, password: string) => Promise<OpsLoginResult>;
  logout: (reason?: "manual" | "idle" | "expired") => void;
  /** Hết phiên khi quá thời gian tối đa (gọi định kỳ từ layout). */
  checkExpiry: () => void;
}

export const useOpsAuth = create<OpsAuthState>((set, get) => ({
  session: typeof window === "undefined" ? null : readSession(),

  login: async (loginInput, password) => {
    if (!OPS_CONFIGURED) {
      return { ok: false, error: "Chưa cấu hình tài khoản Operator trên máy này." };
    }
    const lock = readLock();
    if (lock.lockedUntil > Date.now()) {
      return {
        ok: false,
        error: "Đăng nhập tạm khoá do nhập sai nhiều lần.",
        lockedUntil: lock.lockedUntil,
      };
    }
    const loginOk = loginInput.trim().toLowerCase() === CONFIG.login;
    // Luôn băm mật khẩu kể cả khi tên đăng nhập sai, để thời gian phản hồi như nhau.
    const digest = await pbkdf2Hex(password);
    if (loginOk && safeEqual(digest, CONFIG.hash)) {
      writeLock({ failed: 0, lockedUntil: 0 });
      const session: OpsSession = { login: CONFIG.login, startedAt: Date.now() };
      window.sessionStorage.setItem(KEY_SESSION, JSON.stringify(session));
      set({ session });
      recordAudit("login", "Operator đăng nhập");
      return { ok: true };
    }
    const failed = lock.failed + 1;
    if (failed >= MAX_FAILED) {
      const lockedUntil = Date.now() + LOCK_MS;
      writeLock({ failed: 0, lockedUntil });
      recordAudit("login_locked", `Khoá đăng nhập ${LOCK_MS / 60000} phút sau ${MAX_FAILED} lần sai`);
      return { ok: false, error: "Sai quá nhiều lần. Đăng nhập tạm khoá 5 phút.", lockedUntil };
    }
    writeLock({ failed, lockedUntil: 0 });
    recordAudit("login_failed", `Đăng nhập Operator thất bại (lần ${failed}/${MAX_FAILED})`);
    return { ok: false, error: "Thông tin đăng nhập không đúng." };
  },

  logout: (reason = "manual") => {
    if (!get().session) return;
    try {
      window.sessionStorage.removeItem(KEY_SESSION);
    } catch {
      // bỏ qua
    }
    set({ session: null });
    recordAudit(reason === "idle" ? "idle_logout" : "logout",
      reason === "idle" ? "Tự đăng xuất do không thao tác" : reason === "expired" ? "Hết thời gian phiên" : "Operator đăng xuất");
  },

  checkExpiry: () => {
    const s = get().session;
    if (s && Date.now() - s.startedAt > SESSION_MAX_MS) get().logout("expired");
  },
}));
