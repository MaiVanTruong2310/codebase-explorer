import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import { PlannedTag } from "../../components/ui/PlannedTag";

/**
 * Các khối hướng dẫn kết nối MCP connector, dùng chung cho tab "Kết nối MCP" trong console và
 * trang Tài liệu.
 *
 * Phải khớp backend (backend/src/explorer/connector/, docs/design/mcp-server.md): một URL chung
 * `/api/mcp` trên cùng origin với giao diện, đăng nhập bằng OAuth (Claude tự đăng ký client,
 * người dùng chọn workspace ở trang đồng ý), không cần tạo token. Danh sách tool phải khớp
 * `connector/server.py`; phần chưa làm ghi "Sắp có".
 */

type ClientKind = "claude-app" | "claude-code";

const CLIENTS: { id: ClientKind; label: string }[] = [
  { id: "claude-app", label: "Claude (web, desktop)" },
  { id: "claude-code", label: "Claude Code" },
];

export const MCP_TOOLS: { name: string; text: string }[] = [
  { name: "list_repos", text: "Liệt kê repo bạn xem được trong workspace đã chọn." },
  { name: "search_nodes", text: "Tìm file, lớp, hàm theo tên trong một repo." },
  { name: "get_node", text: "Thông tin một node và các node con trực tiếp." },
  { name: "get_neighbors", text: "Nơi gọi và được gọi quanh một hàm hoặc lớp, kèm mức tin cậy." },
];

/** URL của MCP server: cùng origin với giao diện (Vercel/Vite chuyển tiếp `/api` tới backend). */
export function mcpServerUrl(origin: string = window.location.origin): string {
  return `${origin.replace(/\/+$/, "")}/api/mcp`;
}

export function McpServerUrlCard() {
  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Địa chỉ MCP server</CardTitle>
        <CardDescription>
          Một địa chỉ chung cho mọi workspace; workspace được chọn lúc đồng ý kết nối.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <CodeBlock code={mcpServerUrl()} language="text" filename="URL" />
      </CardContent>
    </Card>
  );
}

export function McpConnectStepsCard() {
  const [client, setClient] = useState<ClientKind>("claude-app");
  const url = mcpServerUrl();

  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Cách kết nối</CardTitle>
        <CardDescription>
          Cần tài khoản Codebase Explorer. Đăng nhập trong trình duyệt trước, rồi làm theo các
          bước dưới đây.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="site-stack">
          <div className="site-cluster site-cluster--sm" role="group" aria-label="Chọn ứng dụng">
            {CLIENTS.map((c) => (
              <Button
                key={c.id}
                type="button"
                size="sm"
                aria-pressed={client === c.id}
                variant={client === c.id ? "primary" : "secondary"}
                onClick={() => setClient(c.id)}
              >
                {c.label}
              </Button>
            ))}
          </div>

          {client === "claude-app" ? (
            <ol className="site-stack site-stack--sm">
              <li>
                Trong Claude, mở phần cài đặt <strong>Connectors</strong> và chọn thêm custom
                connector (nếu gói Claude của bạn cho phép).
              </li>
              <li>Dán địa chỉ MCP server, đặt tên tuỳ ý rồi bấm kết nối.</li>
              <li>Ở trang đồng ý, chọn workspace và bấm <strong>Đồng ý</strong>.</li>
            </ol>
          ) : (
            <div className="site-stack site-stack--sm">
              <CodeBlock
                code={`claude mcp add --transport http codebase-explorer ${url}`}
                language="bash"
                filename="terminal"
              />
              <p className="ce-field-hint">
                Sau đó trong Claude Code gõ <code className="site-mono">/mcp</code>, chọn{" "}
                <code className="site-mono">codebase-explorer</code> và chọn Authenticate. Trình
                duyệt mở trang đồng ý; chọn workspace và bấm Đồng ý.
              </p>
            </div>
          )}

          <p className="ce-field-hint">
            Ứng dụng khác hỗ trợ MCP qua HTTP và OAuth có thể dùng được, nhưng chưa được kiểm tra.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

export function McpToolsCard() {
  return (
    <Card variant="default" padding="md">
      <CardHeader>
        <CardTitle>Công cụ Claude dùng được</CardTitle>
        <CardDescription>
          Đều chỉ đọc. Repo hiện ra theo quyền xem của bạn trong workspace đã chọn.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="site-stack site-stack--sm">
          {MCP_TOOLS.map((t) => (
            <li key={t.name}>
              <code className="site-mono">{t.name}</code>: {t.text}
            </li>
          ))}
          <li>
            Impact, bài test liên quan, trace, code chết, kiến trúc <PlannedTag />
          </li>
        </ul>
      </CardContent>
    </Card>
  );
}
