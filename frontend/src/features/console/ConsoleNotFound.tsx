import { Link } from "../../app/router";
import { SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { CONSOLE_PATHS } from "./consolePaths";

/** Đường dẫn con không tồn tại trong console (chỉ hiện khi đã đăng nhập). */
export function ConsoleNotFound() {
  return (
    <div className="ce-console-page">
      <div className="empty ce-empty--custom">
        <SnowflakeStage stage={3} broken size={64} />
        <h2>Không tìm thấy trang này trong console</h2>
        <p className="muted">Đường dẫn có thể đã đổi. Quay về tổng quan để tiếp tục.</p>
        <p>
          <Link to={CONSOLE_PATHS.home} className="ce-link-accent">
            Về tổng quan &rarr;
          </Link>
        </p>
      </div>
    </div>
  );
}
