import { useId, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { CodeBlock } from "../../components/ui/CodeBlock";
import { CodeIcon, TerminalIcon } from "../../components/ui/Icons";
import { InputField, SelectField } from "../../components/ui/InputField";
import { PlannedTag } from "../../components/ui/PlannedTag";
import { type McpTokenScope, useAuthStore } from "../auth/authStore";

type McpClientType = "claude" | "cursor" | "curl" | "vscode";
type McpTransport = "http" | "stdio";

export interface McpConfigGeneratorProps {
  className?: string;
}

/** Trình tạo cấu hình JSON & CLI kết nối MCP cho Claude Code, Cursor, cURL và VS Code. */
export function McpConfigGenerator({ className = "" }: McpConfigGeneratorProps) {
  const session = useAuthStore((s) => s.session);
  const tokens = useAuthStore((s) => s.tokens);
  const readOnlyCheckboxId = useId();

  const [client, setClient] = useState<McpClientType>("claude");
  const [transport, setTransport] = useState<McpTransport>("http");
  const [repoId, setRepoId] = useState<string>("acme-tech/fastapi-payments");
  const [tokenInput, setTokenInput] = useState<string>(
    session && tokens[0]?.prefix ? tokens[0].prefix : "ce_mcp_live_8a3f92c1••••",
  );
  const [scope, setScope] = useState<McpTokenScope>(tokens[0]?.scope ?? "read:graph");
  const [readOnly, setReadOnly] = useState<boolean>(true);

  const safeRepoId = repoId.trim() || "acme-tech/fastapi-payments";
  const tokenPlaceholder = tokenInput.trim() || "${CE_MCP_TOKEN}";

  function buildConfigObject(): Record<string, unknown> {
    if (client === "claude") {
      return {
        mcpServers: {
          "codebase-explorer":
            transport === "http"
              ? {
                  type: "http",
                  url: "https://app.codebase-explorer.vn/mcp",
                  headers: {
                    Authorization: `Bearer ${tokenPlaceholder}`,
                    "X-CE-Repo": safeRepoId,
                    "X-CE-Scope": scope,
                  },
                  readOnly,
                }
              : {
                  type: "stdio",
                  command: "python",
                  args: ["-m", "explorer.mcp_bridge", "--repo", safeRepoId],
                  env: {
                    CE_MCP_TOKEN: tokenPlaceholder,
                    CE_SCOPE: scope,
                    CE_READ_ONLY: String(readOnly),
                  },
                },
        },
      };
    }

    if (client === "cursor") {
      return {
        mcpServers: {
          "codebase-explorer-cursor": {
            transport,
            ...(transport === "http"
              ? { url: "https://app.codebase-explorer.vn/mcp" }
              : {
                  command: "python",
                  args: ["-m", "explorer.mcp_bridge", "--repo", safeRepoId],
                }),
            env: {
              CE_REPO_ID: safeRepoId,
              CE_SCOPE: scope,
              CE_READ_ONLY: String(readOnly),
              CE_MCP_TOKEN: tokenPlaceholder,
            },
          },
        },
      };
    }

    if (client === "curl") {
      return {
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: {
          name: "impact",
          arguments: {
            repo_id: safeRepoId,
            node: "app/api.py::handle_checkout",
            depth: 2,
            scope,
            read_only: readOnly,
          },
        },
      };
    }

    return {
      servers: {
        "codebase-explorer":
          transport === "http"
            ? {
                type: "http",
                url: "https://app.codebase-explorer.vn/mcp",
                headers: {
                  Authorization: `Bearer ${tokenPlaceholder}`,
                  "X-CE-Repo": safeRepoId,
                },
                env: {
                  CE_SCOPE: scope,
                  CE_READ_ONLY: String(readOnly),
                },
              }
            : {
                type: "stdio",
                command: "python",
                args: ["-m", "explorer.mcp_bridge", "--repo", safeRepoId],
                env: {
                  CE_MCP_TOKEN: tokenPlaceholder,
                  CE_SCOPE: scope,
                  CE_READ_ONLY: String(readOnly),
                },
              },
      },
    };
  }

  const configObject = buildConfigObject();
  const configJson = JSON.stringify(configObject, null, 2);
  const configFilename =
    client === "claude"
      ? ".mcp.json"
      : client === "cursor"
        ? ".cursor/mcp.json"
        : client === "curl"
          ? "mcp-rpc-payload.json"
          : ".vscode/mcp.json";

  const cliCommand =
    client === "claude"
      ? `claude mcp add --transport ${transport} codebase-explorer https://app.codebase-explorer.vn/mcp`
      : `curl -H "Authorization: Bearer ${tokenPlaceholder}" "https://app.codebase-explorer.vn/api/repos/${encodeURIComponent(safeRepoId)}/graph?depth=2"`;

  return (
    <Card variant="elevated" padding="md" className={`ce-mcp-gen ${className}`.trim()}>
      <CardHeader>
        <div className="site-cluster ce-justify-between">
          <div className="site-cluster site-cluster--sm">
            <CodeIcon size={18} />
            <CardTitle as="h2">Trình tạo cấu hình MCP</CardTitle>
            <PlannedTag label="Xem trước · MCP server sắp có" />
          </div>
          <Badge variant="kind-mcp" size="sm" mono>
            {scope}
          </Badge>
        </div>
        <CardDescription>
          Xem trước cấu hình kết nối Claude Code, Cursor hay VS Code khi MCP server phát hành.
          Mọi thứ chạy trên trình duyệt, không gửi token đi đâu.
        </CardDescription>
      </CardHeader>

      <CardContent>
        <div className="ce-mcp-client-bar" role="group" aria-label="Chọn MCP Client">
          <button
            type="button"
            className="ce-mcp-client-btn"
            aria-pressed={client === "claude"}
            onClick={() => setClient("claude")}
          >
            <TerminalIcon size={15} />
            <span>Claude Code</span>
          </button>
          <button
            type="button"
            className="ce-mcp-client-btn"
            aria-pressed={client === "cursor"}
            onClick={() => setClient("cursor")}
          >
            <CodeIcon size={15} />
            <span>Cursor</span>
          </button>
          <button
            type="button"
            className="ce-mcp-client-btn"
            aria-pressed={client === "curl"}
            onClick={() => setClient("curl")}
          >
            <TerminalIcon size={15} />
            <span>cURL</span>
          </button>
          <button
            type="button"
            className="ce-mcp-client-btn"
            aria-pressed={client === "vscode"}
            onClick={() => setClient("vscode")}
          >
            <CodeIcon size={15} />
            <span>VS Code</span>
          </button>
        </div>

        <div className="ce-mcp-controls">
          <InputField
            label="Repository ID / Slug"
            value={repoId}
            onChange={(e) => setRepoId(e.target.value)}
            placeholder="acme-tech/fastapi-payments"
          />
          <InputField
            label="Token mẫu (Demo)"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="ce_mcp_live_8a3f92c1••••"
          />
          <SelectField
            label="Giao thức kết nối"
            value={transport}
            onChange={(e) => setTransport(e.target.value as McpTransport)}
            options={[
              { value: "http", label: "Streamable HTTP (Hosted)" },
              { value: "stdio", label: "Stdio Bridge (Local CLI)" },
            ]}
          />
          <SelectField
            label="Phạm vi Token (Scope)"
            value={scope}
            onChange={(e) => setScope(e.target.value as McpTokenScope)}
            options={[
              { value: "read:graph", label: "read:graph (Đồ thị & Search)" },
              { value: "read:impact", label: "read:impact (Impact & Trace)" },
              { value: "read:all", label: "read:all (Đồ thị + Đọc code)" },
            ]}
          />
        </div>

        <label htmlFor={readOnlyCheckboxId} className="ce-mcp-checkbox-row">
          <input
            id={readOnlyCheckboxId}
            type="checkbox"
            checked={readOnly}
            onChange={(e) => setReadOnly(e.target.checked)}
          />
          <span>Chế độ chỉ đọc (Read-only — chỉ truy vấn đồ thị, chặn thao tác rescan)</span>
        </label>

        {/* showLineNumbers={false} giữ nguyên JSON thuần bên trong <pre><code> */}
        <CodeBlock
          code={configJson}
          language="json"
          filename={configFilename}
          showLineNumbers={false}
        />

        <CodeBlock
          code={cliCommand}
          language="bash"
          filename="quick-verify.sh"
          showLineNumbers={false}
        />
      </CardContent>
    </Card>
  );
}
