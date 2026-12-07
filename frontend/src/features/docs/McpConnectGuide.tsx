import { McpConnectStepsCard, McpServerUrlCard, McpToolsCard } from "../mcp/McpConnect";

/**
 * Hướng dẫn kết nối Claude với MCP server trên trang Tài liệu. Dùng chung khối với tab
 * "Kết nối MCP" trong console (features/mcp/McpConnect.tsx).
 */
export function McpConnectGuide() {
  return (
    <div className="site-stack">
      <h2 className="site-h2">Kết nối Claude với MCP server</h2>
      <p className="site-lead">
        Claude (web, desktop) và Claude Code đọc đồ thị code của bạn qua MCP. Đăng nhập bằng
        OAuth, không cần tạo token; workspace được chọn ở trang đồng ý. Claude chỉ đọc đồ thị
        (tên, đường dẫn, số dòng, lời gọi), không đọc mã nguồn và không thay đổi dữ liệu.
      </p>
      <McpServerUrlCard />
      <McpConnectStepsCard />
      <McpToolsCard />
    </div>
  );
}
