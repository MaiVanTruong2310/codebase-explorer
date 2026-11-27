import { useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { GitBranchIcon, NetworkIcon, SparklesIcon } from "../../components/ui/Icons";
import {
  GRAPH_PREVIEW_EDGES,
  GRAPH_PREVIEW_NODES,
  type ConfidenceLevel,
  type GraphPreviewNode,
  type PreviewMode,
} from "./homeData";

const CONF_LABELS: Record<ConfidenceLevel, string> = {
  high: "Cao (high)",
  medium: "Vừa (medium)",
  low: "Thấp (low)",
};

function confidenceBadgeVariant(conf: ConfidenceLevel) {
  if (conf === "high") return "conf-high" as const;
  if (conf === "medium") return "conf-medium" as const;
  return "conf-low" as const;
}

/** Khung xem trước Call Graph / Impact / MCP Flow tương tác trên Trang chủ. */
export function InteractiveGraphPreview() {
  const [mode, setMode] = useState<PreviewMode>("graph");
  const [selectedId, setSelectedId] = useState<string>(GRAPH_PREVIEW_NODES[0].id);

  const selectedNode =
    GRAPH_PREVIEW_NODES.find((node) => node.id === selectedId) ?? GRAPH_PREVIEW_NODES[0];

  const incomingEdges = GRAPH_PREVIEW_EDGES.filter((edge) => edge.to === selectedNode.id);
  const outgoingEdges = GRAPH_PREVIEW_EDGES.filter((edge) => edge.from === selectedNode.id);

  const nodeById = new Map<string, GraphPreviewNode>(
    GRAPH_PREVIEW_NODES.map((node) => [node.id, node]),
  );

  const tier1Nodes = GRAPH_PREVIEW_NODES.filter((n) => n.tier === 1);
  const tier2Nodes = GRAPH_PREVIEW_NODES.filter((n) => n.tier === 2);
  const tier3Nodes = GRAPH_PREVIEW_NODES.filter((n) => n.tier === 3);

  function getNodeClassName(node: GraphPreviewNode): string {
    const classes = ["ce-gp-node"];
    if (mode === "impact") {
      if (node.blastAffected) {
        classes.push("ce-gp-node--impact");
      } else {
        classes.push("ce-gp-node--dim");
      }
    } else if (mode === "mcp") {
      if (node.kind === "mcp") {
        classes.push("ce-gp-node--mcp");
      } else if (!node.mcpRelated) {
        classes.push("ce-gp-node--dim");
      }
    }
    return classes.join(" ");
  }

  function renderNodeButton(node: GraphPreviewNode) {
    const isSelected = node.id === selectedNode.id;
    return (
      <button
        key={node.id}
        type="button"
        className={getNodeClassName(node)}
        aria-pressed={isSelected}
        onClick={() => setSelectedId(node.id)}
      >
        <div className="ce-gp-node-top">
          <Badge variant={node.kindBadge} size="sm" mono>
            {node.kindLabel}
          </Badge>
          {node.isGodNode ? (
            <Badge variant="accent" size="sm">
              God Node &bull; {node.fanIn} callers
            </Badge>
          ) : mode === "impact" && node.blastAffected ? (
            <Badge variant="warn" size="sm" mono>
              depth {node.blastDepth ?? 0}
            </Badge>
          ) : null}
        </div>
        <span className="ce-gp-node-id">{node.symbol}</span>
        <span className="ce-gp-node-sub site-mono">{node.file}</span>
      </button>
    );
  }

  return (
    <div className="ce-gp-shell ce-gp-shell--beam" aria-label="Bản xem trước đồ thị Call Graph tương tác">
      <div className="ce-gp-chrome" aria-hidden="true">
        <div className="ce-gp-dots">
          <span className="ce-gp-dot ce-gp-dot--close" />
          <span className="ce-gp-dot ce-gp-dot--min" />
          <span className="ce-gp-dot ce-gp-dot--max" />
        </div>
        <span className="ce-gp-addr site-mono">tree-sitter://payments-core/call-graph</span>
        <span className="ce-gp-live-pill site-mono">AST LIVE</span>
      </div>
      <div className="ce-gp-head">
        <div className="ce-gp-title-wrap">
          <NetworkIcon size={16} />
          <span>payments-core &bull; AST Preview</span>
          <Badge variant="neutral" size="sm">
            Demo
          </Badge>
        </div>

        <div className="ce-gp-modes" role="group" aria-label="Chế độ đồ thị xem trước">
          <button
            type="button"
            className="ce-gp-mode-btn"
            aria-pressed={mode === "graph"}
            onClick={() => setMode("graph")}
          >
            <NetworkIcon size={13} />
            <span>Call Graph</span>
          </button>
          <button
            type="button"
            className="ce-gp-mode-btn"
            aria-pressed={mode === "impact"}
            onClick={() => setMode("impact")}
          >
            <GitBranchIcon size={13} />
            <span>Impact</span>
          </button>
          <button
            type="button"
            className="ce-gp-mode-btn"
            aria-pressed={mode === "mcp"}
            onClick={() => setMode("mcp")}
          >
            <SparklesIcon size={13} />
            <span>MCP Flow</span>
          </button>
        </div>
      </div>

      <div className="ce-gp-canvas">
        <div className="ce-gp-tier-label">
          <span>Điểm vào &amp; Kiểm thử</span>
          <span className="site-mono">depth 0..1</span>
        </div>
        <div className="ce-gp-tier">{tier1Nodes.map(renderNodeButton)}</div>

        <div className="ce-gp-connector">
          <span>CALLS / USES_FIXTURE (high confidence)</span>
        </div>

        <div className="ce-gp-tier ce-gp-tier--single">{tier2Nodes.map(renderNodeButton)}</div>

        <div className="ce-gp-connector">
          <span>MCP_CALLS &bull; CALLS (high / medium / low)</span>
        </div>

        <div className="ce-gp-tier">{tier3Nodes.map(renderNodeButton)}</div>
      </div>

      <div className="ce-gp-inspector" aria-live="polite">
        <div className="ce-gp-inspector-head">
          <strong className="site-mono site-break ce-text-sm">
            {selectedNode.symbol}
          </strong>
          <div className="site-cluster site-cluster--sm">
            <Badge variant={selectedNode.kindBadge} size="sm" mono>
              {selectedNode.kindLabel}
            </Badge>
            {mode === "impact" ? (
              <Badge variant={selectedNode.blastAffected ? "warn" : "neutral"} size="sm">
                {selectedNode.blastAffected
                  ? `Blast Radius: depth ${selectedNode.blastDepth ?? 0}`
                  : "Ngoài phạm vi ảnh hưởng"}
              </Badge>
            ) : null}
          </div>
        </div>

        <p className="ce-mkt-muted ce-text-xs">
          {selectedNode.summary}
        </p>

        <div className="ce-gp-inspector-grid">
          <div className="ce-gp-edge-group">
            <span className="ce-gp-edge-label">Callers ({incomingEdges.length})</span>
            {incomingEdges.length === 0 ? (
              <span className="ce-mkt-muted ce-text-xs">
                Entry point — không có caller trực tiếp.
              </span>
            ) : (
              <div className="ce-gp-edge-list">
                {incomingEdges.map((edge) => {
                  const source = nodeById.get(edge.from);
                  if (!source) return null;
                  return (
                    <button
                      key={`${edge.from}-${edge.to}`}
                      type="button"
                      className="ce-gp-edge-chip"
                      onClick={() => setSelectedId(source.id)}
                    >
                      <span
                        className={`ce-conf-circle ce-conf-circle--${edge.confidence}`}
                        aria-hidden="true"
                      />
                      <span>{source.symbol.split("::")[1] ?? source.symbol}</span>
                      <Badge variant={confidenceBadgeVariant(edge.confidence)} size="sm">
                        {CONF_LABELS[edge.confidence]}
                      </Badge>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="ce-gp-edge-group">
            <span className="ce-gp-edge-label">Callees ({outgoingEdges.length})</span>
            {outgoingEdges.length === 0 ? (
              <span className="ce-mkt-muted ce-text-xs">
                Node lá — không gọi thêm symbol nội bộ.
              </span>
            ) : (
              <div className="ce-gp-edge-list">
                {outgoingEdges.map((edge) => {
                  const target = nodeById.get(edge.to);
                  if (!target) return null;
                  return (
                    <button
                      key={`${edge.from}-${edge.to}`}
                      type="button"
                      className="ce-gp-edge-chip"
                      onClick={() => setSelectedId(target.id)}
                    >
                      <span
                        className={`ce-conf-circle ce-conf-circle--${edge.confidence}`}
                        aria-hidden="true"
                      />
                      <span>{target.symbol.split("::")[1] ?? target.symbol}</span>
                      <Badge variant={confidenceBadgeVariant(edge.confidence)} size="sm">
                        {edge.via}
                      </Badge>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        <p className="ce-mkt-muted ce-text-xs">
          Độ tin cậy cạnh:{" "}
          <span className="ce-conf-circle ce-conf-circle--high" aria-hidden="true" /> Cao &bull;{" "}
          <span className="ce-conf-circle ce-conf-circle--medium" aria-hidden="true" /> Vừa &bull;{" "}
          <span className="ce-conf-circle ce-conf-circle--low" aria-hidden="true" /> Thấp. Giới
          hạn phân tích tĩnh: không bao gồm dynamic{" "}
          <code className="ce-mkt-inline-code">getattr</code> hoặc callback lúc runtime.
        </p>
      </div>
    </div>
  );
}
