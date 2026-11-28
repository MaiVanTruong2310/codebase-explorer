import { useAuditLog } from "./auditLog";
import type { AuditAction } from "./auditLog";

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "medium" });

const ACTION_LABEL: Record<AuditAction, string> = {
  login: "Đăng nhập",
  login_failed: "Đăng nhập thất bại",
  login_locked: "Khoá đăng nhập",
  logout: "Đăng xuất",
  idle_logout: "Tự đăng xuất",
  price_draft_saved: "Lưu nháp giá",
  price_published: "Phát hành giá",
  price_draft_discarded: "Huỷ nháp giá",
  maintenance_on: "Bật bảo trì",
  maintenance_off: "Tắt bảo trì",
};

const WARN: AuditAction[] = ["login_failed", "login_locked", "maintenance_on"];

/** Nhật ký thao tác của Operator (chỉ đọc). */
export function OpsAuditPage() {
  const entries = useAuditLog((s) => s.entries);
  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Nhật ký thao tác</h1>
        <p className="ce-console-lead">
          Mọi lần đăng nhập và thay đổi giá. Không sửa hay xoá được từ giao diện. Bản Beta lưu
          500 dòng gần nhất trên trình duyệt này.
        </p>
      </header>
      <div className="ce-ops-table-wrap">
        <table className="ce-ops-table">
          <thead>
            <tr>
              <th scope="col">Thời gian</th>
              <th scope="col">Hành động</th>
              <th scope="col">Chi tiết</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id} className={WARN.includes(e.action) ? "is-warn" : undefined}>
                <td className="site-mono">{TIME_FMT.format(new Date(e.at))}</td>
                <td>{ACTION_LABEL[e.action] ?? e.action}</td>
                <td>{e.detail}</td>
              </tr>
            ))}
            {entries.length === 0 ? (
              <tr>
                <td colSpan={3} className="muted">
                  Chưa có thao tác nào.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
