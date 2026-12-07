import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { InfoIcon } from "../../components/ui/Icons";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { McpConnectStepsCard, McpServerUrlCard, McpToolsCard } from "../mcp/McpConnect";

/** Tab "Kết nối MCP" trong cài đặt tài khoản (khối dùng chung ở features/mcp/McpConnect.tsx). */
export function McpConnectTab() {
  return (
    <div className="site-stack">
      <div className="ce-callout ce-callout--info" role="status">
        <InfoIcon size={17} />
        <span>
          Claude kết nối bằng đăng nhập (OAuth), không cần tạo token. Khi kết nối, trình duyệt
          mở trang đồng ý của Codebase Explorer để bạn chọn workspace. Claude chỉ đọc đồ thị
          code (tên, đường dẫn, số dòng, lời gọi), không đọc mã nguồn và không thay đổi dữ liệu.
        </span>
      </div>

      <McpServerUrlCard />
      <McpConnectStepsCard />
      <McpToolsCard />

      <Card variant="default" padding="md">
        <CardHeader>
          <CardTitle>Quyền truy cập</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="site-stack site-stack--sm">
            <li>
              Bị gỡ khỏi workspace hoặc tài khoản bị khoá thì kết nối mất quyền ngay ở lần gọi
              tiếp theo.
            </li>
            <li>Token truy cập hết hạn sau 1 giờ; Claude tự gia hạn khi bạn còn dùng.</li>
            <li>
              Xem và thu hồi từng kết nối tại đây <PlannedTag />
            </li>
            <li>
              Token cá nhân cho ứng dụng không hỗ trợ đăng nhập OAuth <PlannedTag />
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
