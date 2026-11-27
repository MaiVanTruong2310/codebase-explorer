import type { ReactNode } from "react";
import { Link } from "../../app/router";
import { ShieldCheckIcon } from "../../components/ui/Icons";
import { currentUserOf, useAuthStore } from "../auth/authStore";
import { CONSOLE_PATHS } from "./consolePaths";

/**
 * Chỉ admin đang hoạt động mới thấy nội dung. Vai trò đọc từ hồ sơ người dùng (không từ phiên
 * đã lưu), nên admin vừa bị hạ quyền ở tab khác cũng bị chặn ngay.
 * Trang quản trị dùng thông báo "không có quyền" (403): việc trang tồn tại không cần giấu,
 * khác với repo chưa được cấp (404).
 */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const me = useAuthStore((s) => currentUserOf(s));
  if (me?.role === "admin" && me.isActive !== false) return <>{children}</>;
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
