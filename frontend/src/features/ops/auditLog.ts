import { create } from "zustand";

/**
 * Nhật ký thao tác của Operator: chỉ thêm, không sửa, không xoá từ giao diện. Lưu trên
 * trình duyệt (bản Beta); khi có backend, nhật ký phải nằm ở server và bất biến.
 * Không ghi mật khẩu, token hay dữ liệu của công ty vào nhật ký.
 */

const KEY_AUDIT = "ce.ops.audit";
const MAX_ENTRIES = 500;

export type AuditAction =
  | "login"
  | "login_failed"
  | "login_locked"
  | "logout"
  | "idle_logout"
  | "price_draft_saved"
  | "price_published"
  | "price_draft_discarded"
  | "maintenance_on"
  | "maintenance_off";

export interface AuditEntry {
  id: string;
  at: string;
  action: AuditAction;
  /** Mô tả ngắn, không chứa bí mật. */
  detail: string;
}

function readEntries(): AuditEntry[] {
  try {
    const raw = window.localStorage.getItem(KEY_AUDIT);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed)
      ? parsed.filter(
          (e): e is AuditEntry =>
            typeof e === "object" && e !== null && typeof (e as AuditEntry).action === "string",
        )
      : [];
  } catch {
    return [];
  }
}

interface AuditState {
  entries: AuditEntry[];
  record: (action: AuditAction, detail: string) => void;
}

export const useAuditLog = create<AuditState>((set, get) => ({
  entries: typeof window === "undefined" ? [] : readEntries(),
  record: (action, detail) => {
    const entry: AuditEntry = {
      id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
      at: new Date().toISOString(),
      action,
      detail,
    };
    const next = [entry, ...get().entries].slice(0, MAX_ENTRIES);
    try {
      window.localStorage.setItem(KEY_AUDIT, JSON.stringify(next));
    } catch {
      // Bỏ qua khi localStorage đầy hoặc bị chặn.
    }
    set({ entries: next });
  },
}));

export function recordAudit(action: AuditAction, detail: string): void {
  useAuditLog.getState().record(action, detail);
}
