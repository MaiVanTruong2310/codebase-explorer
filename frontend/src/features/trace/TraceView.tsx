import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "../../api/client";
import type { Confidence, EdgeInfo, NodeInfo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ConfidenceDot,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
  displayName,
  mcpLabel,
} from "../../components/common";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";
import { decoratorLabel } from "../../api/decorators";
import { FollowOverridesToggle } from "../impact/FollowOverridesToggle";
import { QueryLimitations } from "../impact/QueryLimitations";

/** Tìm các đường gọi ngắn nhất từ node đang chọn (source) tới một node đích (target). */
export function TraceView({ repoId, node }: { repoId: string; node: NodeInfo }) {
  const [targetInput, setTargetInput] = useState("");
  const [targetId, setTargetId] = useState<string>("");
  const [depth, setDepth] = useState<number>(8);
  const [minConfidence, setMinConfidence] = useState<Confidence>("low");
  const [kPaths, setKPaths] = useState<number>(5);
  const select = useExplorer((s) => s.select);
  const followOverrides = useExplorer((s) => s.followOverrides);

  const searchQuery = targetInput.trim();
  const suggestions = useQuery({
    queryKey: ["trace-search", repoId, searchQuery],
    queryFn: () => api.search(repoId, searchQuery, 12),
    enabled: searchQuery.length >= 1 && searchQuery !== targetId,
  });

  // Lấy lân cận 2 bước để gợi ý chọn nhanh node đích khi người dùng chưa gõ tìm kiếm.
  const hood = useQuery({
    queryKey: ["graph", repoId, node.id, 2, "low", false],
    queryFn: () => api.graph(repoId, node.id, { depth: 2, minConfidence: "low", imports: false }),
    enabled: node.kind !== "directory",
  });

  const quickTargets = (hood.data?.nodes ?? [])
    .filter((n) => n.id !== node.id && n.kind !== "directory" && n.kind !== "file")
    .slice(0, 6);

  const trace = useQuery({
    queryKey: ["trace", repoId, node.id, targetId, depth, minConfidence, kPaths, followOverrides],
    queryFn: () => api.trace(repoId, node.id, targetId, { depth, minConfidence, kPaths, followOverrides }),
    enabled: targetId.trim().length > 0,
    retry: false,
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (targetInput.trim()) {
      setTargetId(targetInput.trim());
    }
  };

  const pickTarget = (id: string) => {
    setTargetInput(id);
    setTargetId(id);
  };

  const nodesById = new Map((trace.data?.nodes ?? []).map((n) => [n.id, n]));
  const findEdge = (from: string, to: string): EdgeInfo | undefined =>
    (trace.data?.edges ?? []).find((e) => e.source === from && e.target === to);

  return (
    <section className="impact-pane" aria-label="Tìm đường gọi ngắn nhất (Trace)">
      <div className="toolbar">
        <Segmented
          label="Độ sâu"
          value={depth}
          options={[3, 5, 8, 12, 15].map((d) => ({ value: d, label: String(d), title: `tối đa ${d} bước` }))}
          onChange={setDepth}
        />
        <Segmented
          label="Tin cậy"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={setMinConfidence}
        />
        <Segmented
          label="Số đường"
          value={kPaths}
          options={[3, 5, 10].map((k) => ({ value: k, label: String(k), title: `tối đa ${k} đường ngắn nhất` }))}
          onChange={setKPaths}
        />
        <FollowOverridesToggle />
        <span className="spacer" />
        {trace.isFetching && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>

      <div className="impact-body">
        <div className="core-card trace-picker-card">
          <div className="trace-endpoints">
            <div>
              <span className="muted small">Node xuất phát (source):</span>{" "}
              <strong className="mono">{mcpLabel(node.id) ?? displayName(node)}</strong>{" "}
              <span className="muted small mono">({node.id})</span>
            </div>
          </div>

          <form className="trace-form" onSubmit={handleSubmit}>
            <label className="field trace-input-field">
              <span>Chọn hoặc nhập ID node đích (target)</span>
              <input
                aria-label="Node đích"
                value={targetInput}
                onChange={(e) => setTargetInput(e.target.value)}
                placeholder="Tìm theo tên hàm hoặc nhập ID node đích (vd: pkg/mod.py::target_fn)…"
              />
            </label>
            <button type="submit" className="primary" disabled={!targetInput.trim()}>
              Tìm đường gọi
            </button>
          </form>

          {suggestions.data && suggestions.data.length > 0 && searchQuery !== targetId && (
            <div className="trace-suggestions" aria-label="Gợi ý node đích">
              <div className="muted small">Gợi ý khớp “{searchQuery}”:</div>
              <ul className="rows">
                {suggestions.data
                  .filter((n) => n.kind !== "directory")
                  .map((n) => (
                    <li key={n.id}>
                      <button type="button" className="row" onClick={() => pickTarget(n.id)} title={n.id}>
                        <KindBadge kind={n.kind} />
                        <span className="row-name">{mcpLabel(n.id) ?? displayName(n)}</span>
                        <span className="row-file mono">{n.id}</span>
                      </button>
                    </li>
                  ))}
              </ul>
            </div>
          )}

          {quickTargets.length > 0 && (
            <div className="trace-quick-picks">
              <span className="muted small">Chọn nhanh node lân cận:</span>
              <div className="chips">
                {quickTargets.map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    className={`chip trace-chip-btn${targetId === n.id ? " active" : ""}`}
                    onClick={() => pickTarget(n.id)}
                    title={n.id}
                  >
                    {mcpLabel(n.id) ?? displayName(n)}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {!targetId ? (
          <div className="callout" role="status">
            Chọn hoặc nhập một node đích ở trên để tìm đường gọi ngắn nhất từ{" "}
            <strong>{displayName(node)}</strong>.
          </div>
        ) : trace.error ? (
          <ErrorBox error={trace.error} />
        ) : !trace.data ? (
          <Spinner label="Đang tìm đường gọi ngắn nhất…" />
        ) : trace.data.distance === null ? (
          <div className="callout callout-warn" role="status">
            <strong>Không có đường trong {trace.data.depth} bước</strong> từ{" "}
            <code>{displayName(trace.data.source)}</code> tới <code>{displayName(trace.data.target)}</code> ở mức tin
            cậy đã chọn.
            {minConfidence !== "low" && " Thử giảm mức tin cậy xuống “Tất cả” hoặc tăng độ sâu."}
          </div>
        ) : (
          <>
            <div className="stat-row">
              <div className="stat stat-strong">
                <div className="stat-value">{trace.data.distance}</div>
                <div className="stat-label">bước ngắn nhất</div>
              </div>
              <div className="stat">
                <div className="stat-value">{trace.data.paths.length}</div>
                <div className="stat-label">đường ngắn nhất tìm thấy</div>
              </div>
            </div>

            {trace.data.truncated && (
              <p className="muted small">
                Có nhiều hơn {trace.data.paths.length} đường cùng độ dài ngắn nhất; chỉ hiển thị {trace.data.paths.length}{" "}
                đường đầu tiên.
              </p>
            )}

            <ol className="trace-paths" aria-label="Danh sách đường gọi ngắn nhất">
              {trace.data.paths.map((path, idx) => (
                <li key={idx} className="core-card trace-path-card">
                  <div className="core-card-head">
                    <strong>
                      Đường #{idx + 1} ({Math.max(0, path.length - 1)} bước)
                    </strong>
                  </div>
                  <ol className="trace-steps">
                    {path.map((stepId, stepIdx) => {
                      const stepNode = nodesById.get(stepId);
                      const nextId = path[stepIdx + 1];
                      const edge = nextId ? findEdge(stepId, nextId) : undefined;
                      return (
                        <li key={`${stepId}-${stepIdx}`} className="trace-step-item">
                          <button
                            type="button"
                            className="row"
                            onClick={() => select(stepId, "graph")}
                            title={stepId}
                          >
                            <span className="chip mono">#{stepIdx}</span>
                            {stepNode && <KindBadge kind={stepNode.kind} />}
                            <span className="row-name">
                              {mcpLabel(stepId) ?? (stepNode ? displayName(stepNode) : stepId)}
                            </span>
                            {stepNode?.is_test && <span className="tag tag-test">test</span>}
                            {stepNode?.entry_decorator && (
                              <span className="tag tag-entry mono">{decoratorLabel(stepNode.entry_decorator)}</span>
                            )}
                            <span className="row-file mono">{stepNode ? baseName(stepNode.path) : stepId}</span>
                          </button>
                          {edge && (
                            <div className="trace-edge-conn muted small">
                              <span>↓</span>
                              <ConfidenceDot value={edge.confidence} />
                              <span className="mono">{edge.kind}</span>
                              {edge.confidence && <span>({edge.confidence})</span>}
                              {edge.lines.length > 0 && <span className="mono">dòng {edge.lines.join(", ")}</span>}
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                </li>
              ))}
            </ol>
          </>
        )}
        {trace.data && (
          <QueryLimitations
            extra={[
              "Chỉ liệt kê đường ngắn nhất (tối đa số đường đã chọn); đường dài hơn không hiện.",
              "Là đường tĩnh trong đồ thị: không chứng minh code thật sự chạy qua đường đó.",
            ]}
          />
        )}
      </div>
    </section>
  );
}
