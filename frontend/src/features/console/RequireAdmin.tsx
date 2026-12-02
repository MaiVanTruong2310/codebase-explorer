import type { ReactNode } from "react";
import { Link } from "../../app/router";
import { ShieldCheckIcon } from "../../components/ui/Icons";
import { isWorkspaceManager, useAuthStore } from "../auth/authStore";
import { CONSOLE_PATHS } from "./consolePaths";

/**
 * Chỉ owner/admin của workspace đang chọn mới thấy nội dung. Đây chỉ là lớp giao diện: mọi
 * API quản trị vẫn được máy chủ kiểm tra vai trò (AdminDep), nên vai trò vừa bị hạ ở nơi khác
 * sẽ nhận 403 ở lần gọi kế tiếp.
 * Trang quản trị dùng thông báo "không có quyền" (403): việc trang tồn tại không cần giấu,
 * khác với repo chưa được cấp (404).
 */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const allowed = useAuthStore((s) => isWorkspaceManager(s.session?.workspaceRole));
  if (allowed) return <>{children}</>;
  return (
    <div className="ce-console-page">
      <div className="empty ce-empty--custom">
        <ShieldCheckIcon size={40} />
        <h2>Chỉ admin mới truy cập được trang này</h2>
        <p className="muted">
          Quản lý thành viên và quyền repo thuộc về admin của workspace. Liên hệ admin nếu bạn cần
          thay đổi.
        </p>
        <p>
          <Link to={CONSOLE_PATHS.home} className="ce-link-accent">
            Về tổng quan &rarr;
          </Link>
        </p>
      </div>
    </div>
  );
}
