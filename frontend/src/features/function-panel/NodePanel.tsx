import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../../api/client";
import type { EdgeInfo, NodeInfo } from "../../api/types";
import {
  ConfidenceDot,
  ErrorBox,
  KindBadge,
  Spinner,
  baseName,
  displayName,
  mcpLabel,
  mcpParts,
  kindLabel,
  splitId,
} from "../../components/common";
import { SidebarIcon } from "../../components/Resizer";
import { useExplorer } from "../../state/explorer";
import { RefList } from "../impact/ImpactView";
import { CodeView } from "./CodeView";
import { decoratorLabel, isPseudoDecorator } from "../../api/decorators";

/** Thông tin node đang chọn: ai gọi, gọi ai, lời gọi mơ hồ, code. */
export function NodePanel({ repoId, node, onHide }: { repoId: string; node: NodeInfo; onHide: () => void }) {
  const select = useExplorer((s) => s.select);
  const setView = useExplorer((s) => s.setView);
  const view = useExplorer((s) => s.view);
  const isDir = node.kind === "directory";

  // Lân cận 1 bước, mọi mức tin cậy: dùng chung cache với đồ thị khi độ sâu là 1.
  const hood = useQuery({
    queryKey: ["graph", repoId, node.id, 1, "low", false],
    queryFn: () => api.graph(repoId, node.id, { depth: 1, minConfidence: "low", imports: false }),
    enabled: !isDir,
  });

  const edges = hood.data?.edges ?? [];
  // Phần trung tâm: node này, và với class/file thì cả method/hàm bên trong.
  const inside = new Set(hood.data?.members ?? [node.id]);
  const isContainer = inside.size > 1;
  const callers = edges.filter((e) => inside.has(e.target) && !inside.has(e.source));
  const callees = edges.filter((e) => inside.has(e.source) && !inside.has(e.target));
  const internal = edges.filter((e) => inside.has(e.source) && inside.has(e.target) && e.source !== e.target);
  const selfCall = edges.some((e) => e.source === node.id && e.target === node.id);
  const distinct = (list: EdgeInfo[], pick: (e: EdgeInfo) => string) => new Set(list.map(pick)).size;
  const refs = hood.data?.refs ?? [];
  const byId = new Map((hood.data?.nodes ?? []).map((n) => [n.id, n]));
  const file = node.kind === "file" ? node.id : node.path;

  return (
    <aside className="panel" aria-label="Chi tiết node">
      <header className="panel-head">
        <div className="panel-kind">
          <KindBadge kind={node.kind} /> {kindLabel(node.kind)}
          {node.is_test && (
            <span className="tag tag-test" title="Bài test theo quy ước của ngôn ngữ (pytest, unittest, JUnit, go test, xUnit…)">
              test
            </span>
          )}
          {node.entry_decorator && (
            <span className="tag tag-entry mono" title="Điểm vào: decorator framework hoặc quy ước của ngôn ngữ">
              {decoratorLabel(node.entry_decorator)}
            </span>
          )}
          <button
            className="icon-btn panel-hide"
            onClick={onHide}
            title="Ẩn panel chi tiết (Ctrl+Alt+B)"
            aria-label="Ẩn panel chi tiết"
          >
            <SidebarIcon side="right" />
          </button>
        </div>
        <h2 title={node.id}>{mcpLabel(node.id) ?? displayName(node)}</h2>
        <div className="mono muted small" title={node.path}>
          {node.path}
          {node.qualname && node.line !== null && (
            <>
              :{node.line}–{node.end_line}
            </>
          )}
          {node.kind === "file" && node.end_line !== null && <> · {node.end_line} dòng</>}
        </div>
        {!isDir && hood.data && (
          <div className="chips">
            {isContainer && <span className="chip">{inside.size - 1} node bên trong</span>}
            <span className="chip">{distinct(callers, (e) => e.source)} nơi gọi</span>
            <span className="chip">gọi {distinct(callees, (e) => e.target)} hàm</span>
            {refs.length > 0 && <span className="chip chip-warn">{refs.length} lời gọi mơ hồ</span>}
            {selfCall && <span className="chip" title="Có cạnh từ node này tới chính nó">↻ tự gọi</span>}
            {node.entry_decorator && (
              <span className="chip chip-entry mono" title="Điểm vào có thể được framework hoặc runtime gọi">
                Điểm vào: {decoratorLabel(node.entry_decorator)}
              </span>
            )}
            {node.decorators
              .filter((d) => d !== node.entry_decorator)
              .map((d) => (
                <span key={d} className="chip mono" title={isPseudoDecorator(d) ? "Nhãn do bộ phân tích gắn" : "Decorator"}>
                  {decoratorLabel(d)}
                </span>
              ))}
          </div>
        )}
        {!isDir && view !== "impact" && (
          <button className="btn-soft" onClick={() => setView("impact")}>
            Xem impact khi sửa node này →
          </button>
        )}
        {node.kind === "mcp" && <McpNote id={node.id} />}
        {node.has_error && (
          <div className="callout callout-warn">tree-sitter gặp lỗi cú pháp trong file này; kết quả có thể thiếu.</div>
        )}
      </header>

      {isDir ? (
        <p className="muted pad">Thư mục không có cạnh. Chọn một file, class hoặc hàm bên trong.</p>
      ) : hood.error ? (
        <ErrorBox error={hood.error} />
      ) : hood.isLoading ? (
        <Spinner />
      ) : (
        <>
          {isContainer && (
            <p className="muted small pad">
              Gồm lời gọi của mọi method/hàm bên trong {node.kind === "class" ? "class" : "file"} này (lời gọi được
              gắn vào hàm chứa nó, không gắn vào {node.kind === "class" ? "class" : "file"}).
            </p>
          )}
          <Section title={isContainer ? "Được gọi từ bên ngoài" : "Được gọi bởi"} count={callers.length} defaultOpen>
            {node.entry_decorator && (
              <div className="callout callout-info">
                Là điểm vào <code>{decoratorLabel(node.entry_decorator)}</code>. Hàm được framework hoặc runtime
                gọi (MCP tool, route API, task, fixture, <code>main</code>, API export…) theo tên hoặc qua mạng, nên
                lời gọi đó không hiện trong đồ thị
                {callers.length === 0 ? ". 0 nơi gọi ở đây không có nghĩa là hàm không được dùng." : "."}
              </div>
            )}
            <EdgeList
              edges={callers}
              pick={(e) => e.source}
              via={isContainer ? (e) => e.target : undefined}
              byId={byId}
              currentFile={file}
              onOpen={select}
            />
          </Section>
          <Section title={isContainer ? "Gọi ra bên ngoài" : "Gọi tới"} count={callees.length} defaultOpen>
            <EdgeList
              edges={callees}
              pick={(e) => e.target}
              via={isContainer ? (e) => e.source : undefined}
              byId={byId}
              currentFile={file}
              onOpen={select}
            />
          </Section>
          {isContainer && internal.length > 0 && (
            <Section title="Gọi nội bộ" count={internal.length} defaultOpen={false}>
              <EdgeList
                edges={internal}
                pick={(e) => e.target}
                via={(e) => e.source}
                byId={byId}
                currentFile={file}
                onOpen={select}
              />
            </Section>
          )}
          {refs.length > 0 && (
            <Section title="Lời gọi mơ hồ" count={refs.length} defaultOpen={false}>
              <p className="muted small">Khớp quá nhiều hàm cùng tên nên không vẽ thành cạnh. Cần xem code để biết.</p>
              <RefList refs={refs} onOpen={select} />
            </Section>
          )}
        </>
      )}

      {!isDir && node.kind !== "mcp" && <NodeCode repoId={repoId} node={node} />}
    </aside>
  );
}

/** Lời gọi client và decorator server theo từng loại MCP. */
const MCP_SIDES: Record<string, { call: string; decorator: string }> = {
  tool: { call: "call_tool", decorator: "tool" },
  resource: { call: "read_resource", decorator: "resource" },
  prompt: { call: "get_prompt", decorator: "prompt" },
};

/** Giải thích node MCP ảo: hai phía nối với nhau qua giao thức, không phải lời gọi Python. */
function McpNote({ id }: { id: string }) {
  const parts = mcpParts(id);
  const side = parts && MCP_SIDES[parts.kind];
  if (!parts || !side) return null;
  return (
    <div className="callout callout-info">
      Node ảo cho {parts.kind} MCP <code>{parts.key}</code>. Bên trái là nơi gọi{" "}
      <code>
        {side.call}("{parts.key}")
      </code>
      , bên phải là hàm đăng ký bằng <code>@….{side.decorator}()</code>
      {parts.kind === "resource" && " (URI cụ thể được khớp với mẫu như weather://{city})"}. Lời gọi đi qua giao thức MCP;
      nếu nhiều server cùng đăng ký khóa này, server nào nhận lời gọi tùy client kết nối tới đâu khi chạy.
    </div>
  );
}

function Section({
  title,
  count,
  defaultOpen,
  children,
}: {
  title: string;
  count: number;
  defaultOpen: boolean;
  children: ReactNode;
}) {
  return (
    <details className="section" open={defaultOpen}>
      <summary>
        {title} <span className="count">{count}</span>
      </summary>
      <div className="section-body">{children}</div>
    </details>
  );
}

/** Tên ngắn của node: phần cuối của tên trong file, hoặc tên file. */
function shortName(id: string): string {
  const { file, qualname } = splitId(id);
  return qualname ? (qualname.split(".").pop() ?? qualname) : baseName(file);
}

function EdgeList({
  edges,
  pick,
  via,
  byId,
  currentFile,
  onOpen,
}: {
  edges: EdgeInfo[];
  pick: (e: EdgeInfo) => string;
  /** Với class/file: method bên trong ở đầu kia của cạnh (hiện "qua <method>"). */
  via?: (e: EdgeInfo) => string;
  byId: Map<string, NodeInfo>;
  currentFile: string;
  onOpen: (id: string) => void;
}) {
  if (edges.length === 0) return <p className="muted small ce-empty-flake">Không có lời gọi nào trong repo.</p>;
  const rank = { high: 0, medium: 1, low: 2 } as const;
  const sorted = [...edges].sort((a, b) => rank[a.confidence ?? "low"] - rank[b.confidence ?? "low"]);
  return (
    <ul className="rows">
      {sorted.map((e) => {
        const id = pick(e);
        const other = byId.get(id);
        const { file, qualname } = splitId(id);
        const sameFile = file === currentFile;
        const member = via?.(e);
        return (
          <li key={`${e.source}->${e.target}`}>
            <button className="row" onClick={() => onOpen(id)} title={member ? `${id}  (qua ${member})` : id}>
              <ConfidenceDot value={e.confidence} />
              {other && <KindBadge kind={other.kind} />}
              <span className="row-name">{mcpLabel(id) ?? qualname ?? baseName(file)}</span>
              {member && <span className="row-via">↔ {shortName(member)}</span>}
              {!member && !sameFile && qualname && <span className="row-file">{baseName(file)}</span>}
              {e.lines.length > 0 && (
                <span className="row-lines" title={`Dòng gọi: ${e.lines.join(", ")}`}>
                  L{e.lines[0]}
                  {e.lines.length > 1 && ` +${e.lines.length - 1}`}
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Code của node: tải cả file chứa node rồi chọn đúng đoạn, để số dòng là số dòng thật. */
function NodeCode({ repoId, node }: { repoId: string; node: NodeInfo }) {
  const fileId = node.kind === "file" ? node.id : node.path;
  const file = useQuery({ queryKey: ["code", repoId, fileId], queryFn: () => api.code(repoId, fileId) });
  // File quá dài bị cắt ở 2.000 dòng: nếu node nằm ngoài phần đã tải thì tải riêng đoạn của node.
  const outside = !!file.data?.truncated && node.kind !== "file" && (node.end_line ?? 0) > file.data.end_line;
  const own = useQuery({
    queryKey: ["code", repoId, node.id],
    queryFn: () => api.code(repoId, node.id),
    enabled: outside,
  });

  const head = (note?: ReactNode) => (
    <div className="code-head">
      <span className="mono">{baseName(fileId)}</span>
      {note && <span className="muted small">{note}</span>}
    </div>
  );

  if (file.error) return <ErrorBox error={file.error} />;
  if (outside && own.error) return <ErrorBox error={own.error} />;
  if (!file.data || (outside && !own.data)) return <Spinner label="Đang tải code…" />;

  if (outside && own.data) {
    return (
      <section className="code-section">
        {head(`chỉ đoạn dòng ${own.data.start_line}–${own.data.end_line} (số dòng tính từ đầu đoạn)`)}
        <CodeView text={own.data.text} path={fileId} />
      </section>
    );
  }
  const highlight: [number, number] | undefined =
    node.kind !== "file" && node.line !== null ? [node.line, node.end_line ?? node.line] : undefined;
  return (
    <section className="code-section">
      {head(
        file.data.truncated
          ? `${file.data.end_line} dòng đầu (file dài)`
          : highlight
            ? `dòng ${highlight[0]}–${highlight[1]} được tô`
            : `${file.data.end_line} dòng`,
      )}
      <CodeView text={file.data.text} highlight={highlight} path={fileId} />
    </section>
  );
}
