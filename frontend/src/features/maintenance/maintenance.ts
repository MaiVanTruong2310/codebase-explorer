/**
 * Chế độ bảo trì của nền tảng (backend ops/maintenance.py).
 *
 * - Khi bảo trì, mọi API /api (trừ /api/health, /api/maintenance, /api/ops/*) trả 503 với
 *   `code = "maintenance"`. Hai hàm gọi API (api/client.ts, features/auth/remoteAuth.ts) gọi
 *   `redirectIfMaintenance` để đưa người dùng sang trang /maintenance.
 * - Trang Operator bật/tắt qua /api/ops/maintenance với header `X-Ops-Key`. Khoá chỉ giữ
 *   trong sessionStorage của tab (đóng tab là mất), không lưu vào bundle hay localStorage.
 */

export const MAINTENANCE_PATH = "/maintenance";
const KEY_OPS_KEY = "ce.ops.apiKey";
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

export function readOpsKey(): string {
  try {
    return window.sessionStorage.getItem(KEY_OPS_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveOpsKey(value: string): void {
  try {
    if (value) window.sessionStorage.setItem(KEY_OPS_KEY, value);
    else window.sessionStorage.removeItem(KEY_OPS_KEY);
  } catch {
    // bỏ qua: người dùng nhập lại khoá mỗi lần
  }
}

export class OpsApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function opsCall(key: string, init: RequestInit = {}): Promise<MaintenanceStatus> {
  const headers: Record<string, string> = { Accept: "application/json", "X-Ops-Key": key };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch("/api/ops/maintenance", { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // giữ statusText
    }
    if (res.status === 404) detail = "Máy chủ chưa cấu hình khoá Operator (OPS_KEY_SHA256).";
    throw new OpsApiError(res.status, detail);
  }
  return (await res.json()) as MaintenanceStatus;
}

export const opsMaintenanceApi = {
  get: (key: string) => opsCall(key),
  set: (
    key: string,
    input: { enabled: boolean; message: string | null; ends_at: string | null },
  ) => opsCall(key, { method: "PUT", body: JSON.stringify(input) }),
};
