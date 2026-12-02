import { RemoteMembersPage } from "./RemoteMembersPage";

/**
 * Quản trị thành viên (/console/members, chỉ owner/admin; route bọc RequireAdmin). Dữ liệu và
 * quy tắc ở backend (api/routers/admin_users.py); bản demo lưu trên trình duyệt đã gỡ.
 */
export function ConsoleMembersPage() {
  return <RemoteMembersPage />;
}
