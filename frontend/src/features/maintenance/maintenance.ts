/**
 * Chế độ bảo trì của nền tảng (backend ops/maintenance.py).
 *
 * - Khi bảo trì, mọi API /api (trừ /api/health, /api/maintenance, /api/ops/*) trả 503 với
 *   `code = "maintenance"`. Hai hàm gọi API (api/client.ts, features/auth/remoteAuth.ts) gọi
 *   `redirectIfMaintenance` để đưa người dùng sang trang /maintenance.
 * - Trang Operator bật/tắt qua /api/ops/maintenance bằng phiên Operator (cookie HttpOnly
 *   `cbx_ops`, ops/operator_auth.py); không cần nhập khoá trên web.
 */

export const MAINTENANCE_PATH = "/maintenance";
const KEY_RETURN = "ce.maintenance.return";

export interface MaintenanceStatus {
  enabled: boolean;
  message: string;
  ends_at: string | null;
  updated_at?: string | null;
}

/** Trang không bị chuyển hướng khi bảo trì: chính trang bảo trì và khu Operator (để tắt). */
function exempt(pathname: string): boolean {
  return pathname === MAINTENANCE_PATH || pathname.startsWith("/ops");
}

/** Gọi khi API trả lỗi: nếu là 503 bảo trì thì chuyển sang trang bảo trì. */
export function redirectIfMaintenance(status: number, code: string | undefined): void {
  if (status !== 503 || code !== "maintenance") return;
  const { pathname, search } = window.location;
  if (exempt(pathname)) return;
  try {
    window.sessionStorage.setItem(KEY_RETURN, `${pathname}${search}`);
  } catch {
    // sessionStorage bị chặn: về /console khi bảo trì xong
  }
  window.location.assign(MAINTENANCE_PATH);
}

/** Trang đang xem trước khi bị chuyển sang trang bảo trì (chỉ đường dẫn trong ứng dụng). */
export function returnPath(): string {
  try {
    const saved = window.sessionStorage.getItem(KEY_RETURN);
    if (saved && saved.startsWith("/") && !saved.startsWith("//") && !exempt(saved)) {
      return saved;
    }
  } catch {
    // bỏ qua
  }
  return "/console";
}

export async function fetchMaintenance(): Promise<MaintenanceStatus> {
  const res = await fetch("/api/maintenance", { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as MaintenanceStatus;
}

// --- Operator ---

export class OpsApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

/**
 * Lỗi kiểm tra dữ liệu của FastAPI (422, `detail` là mảng `{loc, msg}`): ghép thành một dòng
 * "trường: lỗi" thay vì chỉ "Unprocessable Entity".
 */
function validationText(items: unknown[]): string | null {
  const parts = items.flatMap((item) => {
    if (typeof item !== "object" || item === null) return [];
    const { loc, msg } = item as { loc?: unknown; msg?: unknown };
    if (typeof msg !== "string") return [];
    const field = Array.isArray(loc) ? loc.filter((p) => p !== "body").join(".") : "";
    return [field ? `${field}: ${msg}` : msg];
  });
  return parts.length > 0 ? parts.join("; ") : null;
}

/** Gọi /api/ops bằng phiên Operator (cookie). 401: phiên đã hết, phải đăng nhập lại. */
export async function opsFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api/ops${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = validationText(body.detail) ?? detail;
    } catch {
      // giữ statusText
    }
    if (res.status === 401) detail = "Phiên Operator đã hết hạn. Đăng nhập lại.";
    throw new OpsApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T; // không có nội dung (ví dụ xoá công ty)
  return (await res.json()) as T;
}

export const opsMaintenanceApi = {
  get: () => opsFetch<MaintenanceStatus>("/maintenance"),
  set: (input: { enabled: boolean; message: string | null; ends_at: string | null }) =>
    opsFetch<MaintenanceStatus>("/maintenance", { method: "PUT", body: JSON.stringify(input) }),
};
