import { useEffect, useMemo, useState } from "react";
import type { Confidence, EdgeInfo, NodeInfo } from "../../api/types";
import { useRouter, useSearchParams } from "../../app/router";
import {
  CONFIDENCE_OPTIONS,
  ConfidenceDot,
  KindBadge,
  Segmented,
  baseName,
  displayName,
  kindLabel,
  mcpLabel,
} from "../../components/common";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import {
  ArrowRightIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  RefreshIcon,
} from "../../components/ui/Icons";
import { usePanZoom } from "../../components/usePanZoom";
import { useAuthStore } from "../../features/auth/authStore";
import { CONSOLE_PATHS } from "../../features/console/consolePaths";
import { type View, ancestors } from "../../state/explorer";
import "../../styles/pages-auth.css";
import {
  SANDBOX_REPOS,
  type SandboxRepoFixture,
  getSandboxFileNeighbors,
  getSandboxTestsFor,
  getSandboxTrace,
} from "./sandboxFixtures";

const CONF_ORDER: Record<Confidence, number> = { high: 3, medium: 2, low: 1 };
const VALID_VIEWS = new Set<View>(["graph", "impact", "tests", "neighbors", "trace", "overview"]);

function meetsConfidence(edgeConf: Confidence | null, minConf: Confidence): boolean {
  if (!edgeConf) return true;
  return CONF_ORDER[edgeConf] >= CONF_ORDER[minConf];
}

function parseRepoHash(hash: string): {
  repoId: string | null;
  nodeId: string | null;
  view: View;
} {
  const match = hash.match(/^#\/repo\/([^?]+)(?:\?(.*))?$/);
  if (!match) return { repoId: null, nodeId: null, view: "graph" };
  const params = new URLSearchParams(match[2] ?? "");
  let repoId: string | null = null;
  try {
    repoId = decodeURIComponent(match[1]);
  } catch {
    repoId = match[1];
  }
  const rawView = params.get("view") as View | null;
  const view: View = rawView && VALID_VIEWS.has(rawView) ? rawView : "graph";
  return {
    repoId,
    nodeId: params.get("node"),
    view,
  };
}

function kindColorVar(kind: NodeInfo["kind"]): string {
  switch (kind) {
    case "directory":
      return "var(--kind-directory)";
    case "file":
      return "var(--kind-file)";
    case "class":
      return "var(--kind-class)";
    case "function":
      return "var(--kind-function)";
    case "method":
      return "var(--kind-method)";
    case "mcp":
      return "var(--kind-mcp)";
  }
}

/**
 * Demo Sandbox công khai (/app): dữ liệu mẫu trong trình duyệt, không gọi /api/*.
 * Dữ liệu thật chỉ xem trong console (/console/repos), nơi bắt buộc đăng nhập; link cũ
 * dạng /app?mode=live#/repo/<id> được chuyển thẳng sang đó.
 */
export function CoreBridgePage() {
  const { hash, navigate } = useRouter();
  const [searchParams] = useSearchParams();
  const session = useAuthStore((s) => s.session);
  const liveTarget = `${CONSOLE_PATHS.repos}${hash.startsWith("#/repo/") ? hash : ""}`;

  const parsedHash = useMemo(() => parseRepoHash(hash), [hash]);
  const matchedRepo = useMemo(
    () =>
      parsedHash.repoId
        ? SANDBOX_REPOS.find((r) => r.repo.id === parsedHash.repoId) ?? null
        : null,
    [parsedHash.repoId],
  );
  const isLegacyMappedRepo = Boolean(parsedHash.repoId && !matchedRepo);

  const [activeRepoId, setActiveRepoId] = useState<string>(
    matchedRepo?.repo.id ?? SANDBOX_REPOS[0].repo.id,
  );
  const currentRepo: SandboxRepoFixture = useMemo(
    () => SANDBOX_REPOS.find((r) => r.repo.id === activeRepoId) ?? SANDBOX_REPOS[0],
    [activeRepoId],
  );

  const [selectedNodeId, setSelectedNodeId] = useState<string>(currentRepo.defaultNodeId);
  // Kéo và phóng to / thu nhỏ đồ thị gọi; chọn node khác thì về khung nhìn ban đầu.
  const panZoom = usePanZoom();
  const resetPanZoom = panZoom.reset;
  useEffect(() => {
    resetPanZoom();
  }, [selectedNodeId, resetPanZoom]);
  const [view, setView] = useState<View>(parsedHash.view);
  const [depth, setDepth] = useState<1 | 2>(2);
  const [minConf, setMinConf] = useState<Confidence>("low");
  const [filterText, setFilterText] = useState("");
  const [traceTargetId, setTraceTargetId] = useState<string>("app/services/ledger.py::record_tx");
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(ancestors(currentRepo.defaultNodeId)),
  );

  useEffect(() => {
    const repoToUse = matchedRepo ?? SANDBOX_REPOS[0];
    if (matchedRepo) {
      setActiveRepoId(matchedRepo.repo.id);
    }
    const hasHashNode =
      parsedHash.nodeId && repoToUse.nodes.some((n) => n.id === parsedHash.nodeId);
    const targetNode = hasHashNode && parsedHash.nodeId ? parsedHash.nodeId : repoToUse.defaultNodeId;
    setSelectedNodeId(targetNode);
    setView(parsedHash.view);
    setExpanded(new Set(ancestors(targetNode)));
  }, [matchedRepo, parsedHash.nodeId, parsedHash.view]);

  useEffect(() => {
    // Link cũ bật Live API ngay trên /app: chuyển sang console (ProtectedRoute lo đăng nhập).
    if (searchParams.get("mode") === "live" && searchParams.get("demo") !== "1") {
      navigate(liveTarget, { replace: true });
    }
    // Chỉ xét một lần khi mở trang.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const nodeMap = new Map(currentRepo.nodes.map((n) => [n.id, n]));
  const selectedNode = nodeMap.get(selectedNodeId) ?? nodeMap.get(currentRepo.defaultNodeId) ?? currentRepo.nodes[0];

  function selectSandboxRepo(nextRepoId: string) {
    const next = SANDBOX_REPOS.find((r) => r.repo.id === nextRepoId) ?? SANDBOX_REPOS[0];
    setActiveRepoId(next.repo.id);
    setSelectedNodeId(next.defaultNodeId);
    setExpanded(new Set(ancestors(next.defaultNodeId)));
    setFilterText("");
  }

  function selectSandboxNode(nodeId: string, nextView?: View) {
    setSelectedNodeId(nodeId);
    if (nextView) setView(nextView);
    setExpanded((prev) => {
      const next = new Set(prev);
      for (const a of ancestors(nodeId)) next.add(a);
      return next;
    });
  }

  function toggleExpand(id: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  // Build visible tree rows
  const childrenMap = new Map<string | null, NodeInfo[]>();
  for (const n of currentRepo.nodes) {
    const list = childrenMap.get(n.parent_id) ?? [];
    list.push(n);
    childrenMap.set(n.parent_id, list);
  }

  const query = filterText.trim().toLowerCase();
  const visibleTreeRows: { node: NodeInfo; level: number }[] = [];
  if (query) {
    for (const n of currentRepo.nodes) {
      if (
        n.name.toLowerCase().includes(query) ||
        n.path.toLowerCase().includes(query) ||
        (n.qualname?.toLowerCase().includes(query) ?? false)
      ) {
        visibleTreeRows.push({ node: n, level: 0 });
      }
    }
  } else {
    const walk = (parentId: string | null, level: number) => {
      const kids = childrenMap.get(parentId) ?? [];
      for (const child of kids) {
        visibleTreeRows.push({ node: child, level });
        if (child.has_children && expanded.has(child.id)) {
          walk(child.id, level + 1);
        }
      }
    };
    walk(null, 0);
  }

  // Compute incoming / outgoing edges for selectedNode
  const filteredEdges = currentRepo.edges.filter((e) => meetsConfidence(e.confidence, minConf));
  const incomingEdges = filteredEdges.filter((e) => e.target === selectedNode.id);
  const outgoingEdges = filteredEdges.filter((e) => e.source === selectedNode.id);

  const callerNodes: { node: NodeInfo; edge: EdgeInfo }[] = [];
  for (const e of incomingEdges) {
    const src = nodeMap.get(e.source);
    if (src && !callerNodes.some((x) => x.node.id === src.id)) {
      callerNodes.push({ node: src, edge: e });
    }
  }
  const calleeNodes: { node: NodeInfo; edge: EdgeInfo }[] = [];
  for (const e of outgoingEdges) {
    const tgt = nodeMap.get(e.target);
    if (tgt && !calleeNodes.some((x) => x.node.id === tgt.id)) {
      calleeNodes.push({ node: tgt, edge: e });
    }
  }

  // Impact BFS upstream (who calls selectedNode directly or transitively)
  const impactAffected: { node: NodeInfo; distance: number; confidence: Confidence | null }[] = [];
  const visitedImpact = new Set<string>([selectedNode.id]);
  let frontier: string[] = [selectedNode.id];
  for (let d = 1; d <= depth; d++) {
    const nextFrontier: string[] = [];
    for (const targetId of frontier) {
      for (const e of filteredEdges) {
        if (e.target === targetId && !visitedImpact.has(e.source)) {
          visitedImpact.add(e.source);
          const n = nodeMap.get(e.source);
          if (n && n.kind !== "file" && n.kind !== "directory") {
            impactAffected.push({ node: n, distance: d, confidence: e.confidence });
            nextFrontier.push(n.id);
          }
        }
      }
    }
    frontier = nextFrontier;
  }

  const impactEntries: Record<string, number> = {};
  if (selectedNode.entry_decorator) {
    impactEntries[selectedNode.entry_decorator] = 1;
  }
  for (const item of impactAffected) {
    if (item.node.entry_decorator) {
      impactEntries[item.node.entry_decorator] =
        (impactEntries[item.node.entry_decorator] ?? 0) + 1;
    }
  }
  const affectedTestsCount = impactAffected.filter((x) => x.node.is_test).length + (selectedNode.is_test ? 1 : 0);

  // New core query fixtures for Demo mode
  const sandboxTestsFor = useMemo(
    () => getSandboxTestsFor(currentRepo, selectedNode.id, depth * 3, minConf),
    [currentRepo, selectedNode.id, depth, minConf],
  );
  const sandboxFileNeighbors = useMemo(
    () => getSandboxFileNeighbors(currentRepo, selectedNode.id, minConf),
    [currentRepo, selectedNode.id, minConf],
  );
  const traceCandidates = useMemo(
    () => currentRepo.nodes.filter((n) => n.kind !== "directory" && n.kind !== "file" && n.id !== selectedNode.id),
    [currentRepo.nodes, selectedNode.id],
  );
  const effectiveTraceTargetId =
    traceCandidates.some((n) => n.id === traceTargetId)
      ? traceTargetId
      : (traceCandidates[0]?.id ?? selectedNode.id);
  const sandboxTrace = useMemo(
    () => getSandboxTrace(currentRepo, selectedNode.id, effectiveTraceTargetId, depth * 3, minConf),
    [currentRepo, selectedNode.id, effectiveTraceTargetId, depth, minConf],
  );

  const fileLines = currentRepo.files[selectedNode.path] ?? [
    `# Node ảo hoặc không có nội dung file trực tiếp: ${selectedNode.id}`,
  ];
  const hlStart = selectedNode.line ?? -1;
  const hlEnd = selectedNode.end_line ?? hlStart;
  const shortCommit = currentRepo.repo.commit_sha ? currentRepo.repo.commit_sha.slice(0, 7) : null;

  return (
    <div className="ce-bridge-shell">
      <div className="ce-bridge-banner">
        <div className="site-cluster site-cluster--sm">
          <h1 className="ce-sandbox-title">Core Explorer Sandbox</h1>
          <Badge variant="accent" size="sm" dot>
            Demo Sandbox (Offline-Safe)
          </Badge>

          <label htmlFor="sandbox-repo-select" className="sr-only">
            Chọn repository mẫu
          </label>
          <select
            id="sandbox-repo-select"
            className="ce-bridge-select"
            value={currentRepo.repo.id}
            onChange={(e) => selectSandboxRepo(e.target.value)}
            aria-label="Chọn repository mẫu"
          >
            {SANDBOX_REPOS.map((item) => (
              <option key={item.repo.id} value={item.repo.id}>
                {item.repo.name}
              </option>
            ))}
          </select>

          {shortCommit && (
            <Badge variant="neutral" size="sm" mono>
              commit: {shortCommit}
            </Badge>
          )}
          {currentRepo.repo.scanned_at && (
            <span className="ce-text-muted-xs">
              Quét lúc: {new Date(currentRepo.repo.scanned_at).toLocaleString("vi-VN")}
            </span>
          )}

          <span className="ce-text-muted-sm">
            {session
              ? `${session.tenantName} (${session.email})`
              : "Chế độ khách — 0 truy vấn /api/* tự động"}
          </span>
        </div>

        <div className="site-cluster site-cluster--sm">
          <ButtonLink to={liveTarget} variant="soft" size="sm" rightIcon={<ArrowRightIcon size={14} />}>
            {session ? "Mở console với dữ liệu thật" : "Đăng nhập để dùng dữ liệu thật"}
          </ButtonLink>
          <ButtonLink to="/" variant="ghost" size="sm">
            Trang chủ
          </ButtonLink>
          <ButtonLink to="/docs" variant="ghost" size="sm">
            Tài liệu
          </ButtonLink>
          <ButtonLink to="/pricing" variant="ghost" size="sm">
            Bảng giá
          </ButtonLink>
          <ButtonLink
            to={session ? CONSOLE_PATHS.home : "/login"}
            variant="secondary"
            size="sm"
          >
            {session ? "Console" : "Đăng nhập"}
          </ButtonLink>
        </div>
      </div>

      <div className="ce-sandbox-grid">
        {/* Pane 1: Tree */}
        <aside className="ce-sandbox-pane" aria-label="Cây mã nguồn">
          <div className="ce-sandbox-pane-head">
            <span>Cây mã nguồn &amp; MCP</span>
            <Badge variant="neutral" size="sm" mono>
              {currentRepo.repo.stats?.python_files ?? 0} .py
            </Badge>
          </div>
          <div className="ce-sandbox-pane-body">
            <input
              type="search"
              className="ce-sandbox-filter"
              placeholder="Lọc file, class, hàm, mcp..."
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              aria-label="Lọc cây mã nguồn"
            />

            <ul className="ce-sandbox-tree">
              {visibleTreeRows.map(({ node, level }) => {
                const isExpanded = expanded.has(node.id);
                const isCurrent = node.id === selectedNode.id;
                const label = mcpLabel(node.id) ?? displayName(node);
                return (
                  <li key={node.id}>
                    <button
                      type="button"
                      className="ce-sandbox-tree-btn"
                      style={{ paddingLeft: `${8 + level * 14}px` }}
                      aria-current={isCurrent ? "true" : undefined}
                      onClick={() => {
                        if (node.has_children) toggleExpand(node.id);
                        if (node.kind !== "directory") {
                          selectSandboxNode(node.id);
                        }
                      }}
                    >
                      {node.has_children ? (
                        isExpanded ? (
                          <ChevronDownIcon size={13} />
                        ) : (
                          <ChevronRightIcon size={13} />
                        )
                      ) : null}
                      <KindBadge kind={node.kind} open={isExpanded} />
                      <span className="ce-sandbox-tree-label">{label}</span>
                      {node.is_test && <span className="tag tag-test">test</span>}
                      {node.line ? (
                        <span className="site-mono ce-text-muted-xs">L{node.line}</span>
                      ) : null}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </aside>

        {/* Pane 2: Center Graph / Impact / Tests / File Neighbors / Trace / Overview */}
        <main className="ce-sandbox-pane ce-sandbox-pane--center">
          {isLegacyMappedRepo && parsedHash.repoId ? (
            <div className="ce-callout ce-callout--info">
              <span>
                Đang ánh xạ đường dẫn <code className="site-mono">#/repo/{parsedHash.repoId}</code>
                {parsedHash.nodeId ? (
                  <>
                    {" "}
                    (node: <code className="site-mono">{parsedHash.nodeId}</code>)
                  </>
                ) : null}{" "}
                vào repo mẫu <strong>{currentRepo.repo.name}</strong> trong chế độ Demo Sandbox.
              </span>
            </div>
          ) : null}

          <div className="ce-sandbox-pane-head">
            <span className="site-mono site-break ce-text-xs">
              {currentRepo.repo.name} / {mcpLabel(selectedNode.id) ?? selectedNode.id}
            </span>
            <div className="tabs" role="tablist" aria-label="Chế độ xem đồ thị">
              <button
                type="button"
                role="tab"
                aria-selected={view === "graph"}
                onClick={() => setView("graph")}
              >
                Đồ thị gọi
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === "impact"}
                onClick={() => setView("impact")}
              >
                Impact
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === "tests"}
                onClick={() => setView("tests")}
              >
                Bài test
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === "neighbors"}
                onClick={() => setView("neighbors")}
              >
                Phụ thuộc file
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === "trace"}
                onClick={() => setView("trace")}
              >
                Trace
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === "overview"}
                onClick={() => setView("overview")}
              >
                Tổng quan repo
              </button>
            </div>
          </div>

          <div className="ce-sandbox-toolbar">
            {view === "impact" || view === "tests" || view === "trace" ? (
              <Segmented
                label="Độ sâu"
                value={depth}
                options={[
                  { value: 1, label: "1 bước" },
                  { value: 2, label: "2 bước" },
                ]}
                onChange={setDepth}
              />
            ) : (
              <span className="ce-sandbox-depth-note">
                {view === "overview"
                  ? `Tổng quan kiến trúc & code chết (${currentRepo.repo.name})`
                  : view === "neighbors"
                    ? `Phụ thuộc của file ${sandboxFileNeighbors.file.path}`
                    : "Đồ thị gọi: 1 bước trực tiếp"}
              </span>
            )}

            <Segmented
              label="Tin cậy"
              value={minConf}
              options={CONFIDENCE_OPTIONS}
              onChange={setMinConf}
            />
          </div>

          {view === "graph" ? (
            <>
              <div className="ce-sandbox-canvas">
                <div className="ce-pz-controls" role="group" aria-label="Điều khiển thu phóng">
                  <button type="button" onClick={panZoom.zoomIn} title="Phóng to">
                    +
                  </button>
                  <button type="button" onClick={panZoom.zoomOut} title="Thu nhỏ">
                    −
                  </button>
                  <button type="button" onClick={panZoom.reset} title="Về khung nhìn ban đầu">
                    <RefreshIcon size={13} />
                  </button>
                  <span className="ce-pz-scale" aria-live="polite">
                    {Math.round(panZoom.view.k * 100)}%
                  </span>
                </div>
                <svg
                  {...panZoom.svgProps}
                  className={`ce-sandbox-svg ce-pz-svg${panZoom.dragging ? " is-dragging" : ""}`}
                  viewBox="0 0 720 360"
                  role="img"
                  aria-label={`Call Graph cho ${displayName(selectedNode)}. Kéo để di chuyển, lăn chuột để phóng to hoặc thu nhỏ.`}
                >
                  <defs>
                    <marker
                      id="ce-sb-arrow"
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--muted)" />
                    </marker>
                  </defs>

                  {/* Nền trong suốt phủ cả khung để kéo được ở chỗ trống. */}
                  <rect x={-5000} y={-5000} width={10000} height={10000} fill="transparent" />
                  <g transform={panZoom.transform}>

                  {callerNodes.map(({ node, edge }, idx) => {
                    const total = callerNodes.length;
                    const cy = ((idx + 1) / (total + 1)) * 320 + 20;
                    const dash =
                      edge.confidence === "low"
                        ? "3 4"
                        : edge.confidence === "medium"
                          ? "6 4"
                          : undefined;
                    return (
                      <g key={`in-${node.id}`}>
                        <line
                          x1={205}
                          y1={cy}
                          x2={275}
                          y2={180}
                          stroke={
                            edge.kind === "MCP_CALLS" || edge.kind === "DISPATCHES"
                              ? "var(--kind-mcp)"
                              : "var(--muted)"
                          }
                          strokeWidth={1.8}
                          strokeDasharray={dash}
                          markerEnd="url(#ce-sb-arrow)"
                        />
                      </g>
                    );
                  })}

                  {calleeNodes.map(({ node, edge }, idx) => {
                    const total = calleeNodes.length;
                    const cy = ((idx + 1) / (total + 1)) * 320 + 20;
                    const dash =
                      edge.confidence === "low"
                        ? "3 4"
                        : edge.confidence === "medium"
                          ? "6 4"
                          : undefined;
                    return (
                      <g key={`out-${node.id}`}>
                        <line
                          x1={445}
                          y1={180}
                          x2={510}
                          y2={cy}
                          stroke={
                            edge.kind === "MCP_CALLS" || edge.kind === "DISPATCHES"
                              ? "var(--kind-mcp)"
                              : "var(--accent)"
                          }
                          strokeWidth={1.8}
                          strokeDasharray={dash}
                          markerEnd="url(#ce-sb-arrow)"
                        />
                      </g>
                    );
                  })}

                  {callerNodes.map(({ node }, idx) => {
                    const total = callerNodes.length;
                    const cy = ((idx + 1) / (total + 1)) * 320 + 20;
                    const label = (mcpLabel(node.id) ?? displayName(node)).slice(0, 22);
                    return (
                      <g
                        key={node.id}
                        onClick={() => selectSandboxNode(node.id)}
                      >
                        <rect
                          x={20}
                          y={cy - 20}
                          width={185}
                          height={40}
                          rx={8}
                          fill="var(--surface)"
                          stroke={kindColorVar(node.kind)}
                          strokeWidth={1.5}
                        />
                        <text
                          x={112}
                          y={cy + 4}
                          textAnchor="middle"
                          fill="var(--text)"
                          fontSize={12}
                          fontFamily="var(--mono)"
                        >
                          {label}
                        </text>
                      </g>
                    );
                  })}

                  <g>
                    <rect
                      x={275}
                      y={152}
                      width={170}
                      height={56}
                      rx={10}
                      fill="var(--accent-soft)"
                      stroke="var(--accent)"
                      strokeWidth={2}
                    />
                    <text
                      x={360}
                      y={176}
                      textAnchor="middle"
                      fill="var(--text)"
                      fontSize={12.5}
                      fontWeight={700}
                      fontFamily="var(--mono)"
                    >
                      {(mcpLabel(selectedNode.id) ?? displayName(selectedNode)).slice(0, 20)}
                    </text>
                    <text x={360} y={195} textAnchor="middle" fill="var(--muted)" fontSize={11}>
                      {selectedNode.kind} &bull; {callerNodes.length} in / {calleeNodes.length} out
                    </text>
                  </g>

                  {calleeNodes.map(({ node }, idx) => {
                    const total = calleeNodes.length;
                    const cy = ((idx + 1) / (total + 1)) * 320 + 20;
                    const label = (mcpLabel(node.id) ?? displayName(node)).slice(0, 22);
                    return (
                      <g
                        key={node.id}
                        onClick={() => selectSandboxNode(node.id)}
                      >
                        <rect
                          x={515}
                          y={cy - 20}
                          width={185}
                          height={40}
                          rx={8}
                          fill="var(--surface)"
                          stroke={kindColorVar(node.kind)}
                          strokeWidth={1.5}
                        />
                        <text
                          x={607}
                          y={cy + 4}
                          textAnchor="middle"
                          fill="var(--text)"
                          fontSize={12}
                          fontFamily="var(--mono)"
                        >
                          {label}
                        </text>
                      </g>
                    );
                  })}
                  </g>
                </svg>
              </div>

              <div className="ce-sandbox-legend">
                <span className="site-cluster site-cluster--sm">
                  <ConfidenceDot value="high" /> Tin cậy cao (nét liền)
                </span>
                <span className="site-cluster site-cluster--sm">
                  <ConfidenceDot value="medium" /> Tin cậy vừa (nét đứt)
                </span>
                <span className="site-cluster site-cluster--sm">
                  <ConfidenceDot value="low" /> Tin cậy thấp (nét chấm)
                </span>
                <span>Bấm trực tiếp vào node trái/phải để di chuyển tâm đồ thị.</span>
              </div>
            </>
          ) : view === "impact" ? (
            <div className="ce-sandbox-impact-list">
              <div className="ce-sandbox-kpis">
                <div className="ce-sandbox-kpi">
                  <strong>{impactAffected.length}</strong>
                  <span>Node ảnh hưởng (độ sâu {depth})</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{affectedTestsCount}</strong>
                  <span>Bài test bị ảnh hưởng</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{currentRepo.refs.length}</strong>
                  <span>Refs mơ hồ (&gt; 5 ứng viên)</span>
                </div>
              </div>

              <div className="impact-entries-bar" aria-label="Điểm vào bị ảnh hưởng theo decorator">
                <span className="ce-text-muted-sm">Điểm vào bị ảnh hưởng theo decorator:</span>
                {Object.keys(impactEntries).length === 0 ? (
                  <span className="ce-text-muted-sm">Không có decorator điểm vào nào trong vùng ảnh hưởng.</span>
                ) : (
                  <div className="site-cluster site-cluster--sm">
                    {Object.entries(impactEntries).map(([dec, count]) => (
                      <Badge key={dec} variant="warn" size="sm" mono>
                        @{dec}: {count}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>

              {impactAffected.length === 0 ? (
                <div className="ce-callout ce-callout--info">
                  <span>
                    Không tìm thấy caller ngược chiều ở mức tin cậy <strong>{minConf}</strong> và
                    độ sâu <strong>{depth}</strong>. Thử tăng độ sâu hoặc chọn hàm được gọi phía dưới.
                  </span>
                </div>
              ) : (
                impactAffected.map(({ node, distance, confidence }) => (
                  <button
                    key={node.id}
                    type="button"
                    className="ce-sandbox-node-row"
                    onClick={() => selectSandboxNode(node.id)}
                  >
                    <span className="site-cluster site-cluster--sm">
                      <KindBadge kind={node.kind} />
                      <span className="site-mono site-break ce-text-xs">
                        {mcpLabel(node.id) ?? displayName(node)}
                      </span>
                      {node.is_test ? (
                        <Badge variant="success" size="sm">
                          test
                        </Badge>
                      ) : null}
                      {node.entry_decorator ? (
                        <Badge variant="accent" size="sm" mono>
                          @{node.entry_decorator}
                        </Badge>
                      ) : null}
                    </span>
                    <span className="site-cluster site-cluster--sm">
                      <ConfidenceDot value={confidence} />
                      <Badge variant="neutral" size="sm" mono>
                        {distance} bước
                      </Badge>
                    </span>
                  </button>
                ))
              )}

              {currentRepo.refs.length > 0 ? (
                <details className="section" open>
                  <summary>
                    Lời gọi mơ hồ cần kiểm chứng (`refs`: {currentRepo.refs.length})
                  </summary>
                  <div className="site-stack site-stack--sm">
                    {currentRepo.refs.map((ref) => (
                      <div key={`${ref.source}-${ref.line}`} className="ce-profile-readonly-box">
                        <div>
                          <strong className="site-mono">{ref.via}</strong> tại dòng{" "}
                          <span className="site-mono">L{ref.line}</span> ({ref.candidates.length}{" "}
                          ứng viên)
                        </div>
                        <div className="ce-text-muted-xs">
                          Ứng viên: {ref.candidates.slice(0, 3).join(", ")}...
                        </div>
                      </div>
                    ))}
                  </div>
                </details>
              ) : null}
            </div>
          ) : view === "tests" ? (
            <div className="ce-sandbox-impact-list" aria-label="Bài test của node (Demo)">
              <div className="ce-sandbox-kpis">
                <div className="ce-sandbox-kpi">
                  <strong>{sandboxTestsFor.total}</strong>
                  <span>Bài test tìm thấy</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{sandboxTestsFor.depth}</strong>
                  <span>Bước tối đa</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{sandboxTestsFor.min_confidence}</strong>
                  <span>Mức tin cậy tối thiểu</span>
                </div>
              </div>

              {sandboxTestsFor.tests.length === 0 ? (
                <div className="ce-callout ce-callout--info">
                  <span>
                    Không tìm thấy bài test nào đi tới <strong>{displayName(selectedNode)}</strong> trong{" "}
                    {sandboxTestsFor.depth} bước ở mức tin cậy <strong>{minConf}</strong>.
                  </span>
                </div>
              ) : (
                sandboxTestsFor.tests.map((item) => (
                  <button
                    key={item.node.id}
                    type="button"
                    className="ce-sandbox-node-row"
                    onClick={() => selectSandboxNode(item.node.id, "graph")}
                  >
                    <span className="site-cluster site-cluster--sm">
                      <ConfidenceDot value={item.confidence} />
                      <KindBadge kind={item.node.kind} />
                      <span className="site-mono site-break ce-text-xs">
                        {displayName(item.node)}
                      </span>
                      <span className="tag tag-test">test</span>
                      <span className="ce-text-muted-xs">{baseName(item.node.path)}</span>
                    </span>
                    <span className="site-cluster site-cluster--sm">
                      <Badge variant="neutral" size="sm" mono>
                        {item.distance} bước
                      </Badge>
                      <Badge variant="accent" size="sm" mono>
                        tin cậy: {item.confidence}
                      </Badge>
                    </span>
                  </button>
                ))
              )}

              <div className="callout callout-info core-limitations" aria-label="Giới hạn nhận diện bài test">
                <strong>Giới hạn của kết quả (limitations):</strong>
                <ul className="core-limitations-list">
                  {sandboxTestsFor.limitations.map((lim, idx) => (
                    <li key={idx}>{lim}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : view === "neighbors" ? (
            <div className="ce-sandbox-impact-list" aria-label="Phụ thuộc file (Demo)">
              <div className="core-two-col">
                <div className="core-card">
                  <div className="core-card-head">
                    <strong>
                      Phụ thuộc vào (outgoing){" "}
                      <span className="count">{sandboxFileNeighbors.outgoing.length}</span>
                    </strong>
                  </div>
                  {sandboxFileNeighbors.outgoing.length === 0 ? (
                    <p className="muted small pad">File này không phụ thuộc vào file nào khác.</p>
                  ) : (
                    <ul className="rows">
                      {sandboxFileNeighbors.outgoing.map((item) => (
                        <li key={item.file.id}>
                          <button
                            type="button"
                            className="row"
                            onClick={() => selectSandboxNode(item.file.id, "neighbors")}
                          >
                            <KindBadge kind={item.file.kind} />
                            <span className="row-name">{baseName(item.file.path)}</span>
                            <span className="row-file mono">{item.file.path}</span>
                            {item.imports && <span className="tag tag-import">import</span>}
                            {item.via_mcp && <span className="tag tag-mcp">qua MCP</span>}
                            <span className="chip mono">{item.edge_count} cạnh</span>
                            <span className="chip mono">{item.call_site_count} chỗ gọi</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="core-card">
                  <div className="core-card-head">
                    <strong>
                      Được phụ thuộc bởi (incoming){" "}
                      <span className="count">{sandboxFileNeighbors.incoming.length}</span>
                    </strong>
                  </div>
                  {sandboxFileNeighbors.incoming.length === 0 ? (
                    <p className="muted small pad ce-empty-flake">Không có file nào phụ thuộc vào file này.</p>
                  ) : (
                    <ul className="rows">
                      {sandboxFileNeighbors.incoming.map((item) => (
                        <li key={item.file.id}>
                          <button
                            type="button"
                            className="row"
                            onClick={() => selectSandboxNode(item.file.id, "neighbors")}
                          >
                            <KindBadge kind={item.file.kind} />
                            <span className="row-name">{baseName(item.file.path)}</span>
                            <span className="row-file mono">{item.file.path}</span>
                            {item.imports && <span className="tag tag-import">import</span>}
                            {item.via_mcp && <span className="tag tag-mcp">qua MCP</span>}
                            <span className="chip mono">{item.edge_count} cạnh</span>
                            <span className="chip mono">{item.call_site_count} chỗ gọi</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </div>
          ) : view === "trace" ? (
            <div className="ce-sandbox-impact-list" aria-label="Trace đường gọi ngắn nhất (Demo)">
              <div className="core-card">
                <div className="core-card-head">
                  <strong>
                    Từ <code>{displayName(selectedNode)}</code> tới node đích:
                  </strong>
                  <label className="site-cluster site-cluster--sm">
                    <span className="ce-text-muted-xs">Chọn node đích:</span>
                    <select
                      className="ce-bridge-select"
                      aria-label="Chọn node đích cho Trace"
                      value={effectiveTraceTargetId}
                      onChange={(e) => setTraceTargetId(e.target.value)}
                    >
                      {traceCandidates.map((cand) => (
                        <option key={cand.id} value={cand.id}>
                          {mcpLabel(cand.id) ?? displayName(cand)} ({cand.id})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                {sandboxTrace.distance === null ? (
                  <div className="callout callout-warn" role="status">
                    <strong>Không có đường trong {sandboxTrace.depth} bước</strong> từ{" "}
                    <code>{displayName(sandboxTrace.source)}</code> tới{" "}
                    <code>{displayName(sandboxTrace.target)}</code>.
                  </div>
                ) : (
                  <ol className="trace-paths">
                    {sandboxTrace.paths.map((path, pIdx) => (
                      <li key={pIdx} className="core-card">
                        <strong>
                          Đường #{pIdx + 1} ({sandboxTrace.distance} bước)
                        </strong>
                        <ol className="trace-steps">
                          {path.map((stepId, sIdx) => {
                            const sNode = nodeMap.get(stepId);
                            return (
                              <li key={`${stepId}-${sIdx}`}>
                                <button
                                  type="button"
                                  className="row"
                                  onClick={() => selectSandboxNode(stepId, "graph")}
                                >
                                  <span className="chip mono">#{sIdx}</span>
                                  {sNode && <KindBadge kind={sNode.kind} />}
                                  <span className="row-name">
                                    {mcpLabel(stepId) ?? (sNode ? displayName(sNode) : stepId)}
                                  </span>
                                  <span className="row-file mono">{stepId}</span>
                                </button>
                              </li>
                            );
                          })}
                        </ol>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </div>
          ) : (
            <div className="ce-sandbox-impact-list" aria-label="Tổng quan repo (Demo)">
              <div className="ce-sandbox-kpis">
                <div className="ce-sandbox-kpi">
                  <strong>{currentRepo.architecture.node_counts.file ?? 0}</strong>
                  <span>File Python</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{currentRepo.architecture.tests_total}</strong>
                  <span>Bài test</span>
                </div>
                <div className="ce-sandbox-kpi">
                  <strong>{currentRepo.architecture.import_cycles_total}</strong>
                  <span>Vòng import</span>
                </div>
              </div>

              <div className="impact-entries-bar">
                <span className="ce-text-muted-sm">Điểm vào theo decorator:</span>
                {Object.entries(currentRepo.architecture.entries).map(([dec, count]) => (
                  <span key={dec} className="chip chip-entry mono">
                    @{dec}: <strong>{count}</strong>
                  </span>
                ))}
              </div>

              <div className="core-two-col">
                <div className="core-card">
                  <div className="core-card-head">
                    <strong>
                      Điểm nóng (Hotspots){" "}
                      <span className="count">{currentRepo.architecture.hotspots.length}</span>
                    </strong>
                  </div>
                  <ul className="rows">
                    {currentRepo.architecture.hotspots.map((h) => (
                      <li key={h.node.id}>
                        <button
                          type="button"
                          className="row"
                          onClick={() => selectSandboxNode(h.node.id, "graph")}
                        >
                          <KindBadge kind={h.node.kind} />
                          <span className="row-name">{displayName(h.node)}</span>
                          <span className="chip mono">fan-in: {h.fan_in}</span>
                          <span className="chip mono">fan-out: {h.fan_out}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="core-card">
                  <div className="core-card-head">
                    <strong>
                      Vòng import <span className="count">{currentRepo.architecture.import_cycles_total}</span>
                    </strong>
                  </div>
                  {currentRepo.architecture.import_cycles.length === 0 ? (
                    <p className="muted small pad ce-empty-flake">Không phát hiện vòng import giữa các file.</p>
                  ) : (
                    <ul className="core-cycle-list">
                      {currentRepo.architecture.import_cycles.map((cycle, cIdx) => (
                        <li key={cIdx} className="core-cycle-item">
                          <span className="chip mono">Vòng #{cIdx + 1}</span>
                          <span className="mono small">{cycle.join(" ↔ ")}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              <div className="core-deadcode-grid">
                <div className="core-card">
                  <div className="core-card-head">
                    <strong>
                      Code chết — Ứng viên để xem lại{" "}
                      <span className="count">{currentRepo.deadCode.total}</span>
                    </strong>
                  </div>
                  {currentRepo.deadCode.candidates.length === 0 ? (
                    <p className="muted small pad ce-empty-flake">Không có ứng viên code chết nào.</p>
                  ) : (
                    <ul className="rows">
                      {currentRepo.deadCode.candidates.map((cand) => (
                        <li key={cand.id}>
                          <button
                            type="button"
                            className="row"
                            onClick={() => selectSandboxNode(cand.id, "graph")}
                          >
                            <KindBadge kind={cand.kind} />
                            <span className="row-name">{displayName(cand)}</span>
                            <span className="tag">{kindLabel(cand.kind)}</span>
                            <span className="chip chip-warn">ứng viên để xem lại</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <aside className="core-card core-limitations-aside" aria-label="Giới hạn phân tích code chết">
                  <div className="core-card-head">
                    <strong>Giới hạn của kết quả (limitations)</strong>
                  </div>
                  <ul className="core-limitations-list">
                    {currentRepo.deadCode.limitations.map((lim, idx) => (
                      <li key={idx}>{lim}</li>
                    ))}
                  </ul>
                </aside>
              </div>
            </div>
          )}
        </main>

        {/* Pane 3: Node Detail & Code Viewer */}
        <aside className="ce-sandbox-pane" aria-label="Chi tiết node và mã nguồn">
          <div className="ce-sandbox-pane-head">
            <span>Chi tiết &amp; Mã nguồn</span>
            <Badge variant="neutral" size="sm" mono>
              {selectedNode.line
                ? `L${selectedNode.line}-${selectedNode.end_line ?? selectedNode.line}`
                : selectedNode.kind}
            </Badge>
          </div>
          <div className="ce-sandbox-pane-body site-stack">
            <div className="site-stack site-stack--sm">
              <div className="site-cluster site-cluster--sm">
                <KindBadge kind={selectedNode.kind} />
                <strong className="site-mono site-break ce-block-title">
                  {mcpLabel(selectedNode.id) ?? displayName(selectedNode)}
                </strong>
                {selectedNode.is_test && <span className="tag tag-test">test</span>}
              </div>
              <span className="site-mono site-break ce-text-muted-xs">
                {selectedNode.path}
              </span>
              {(selectedNode.entry_decorator || selectedNode.decorators.length > 0) ? (
                <div className="site-cluster site-cluster--sm">
                  {selectedNode.entry_decorator && (
                    <Badge variant="accent" size="sm" mono>
                      Điểm vào: @{selectedNode.entry_decorator}
                    </Badge>
                  )}
                  {selectedNode.decorators
                    .filter((d) => d !== selectedNode.entry_decorator)
                    .map((dec) => (
                      <Badge key={dec} variant="neutral" size="sm" mono>
                        @{dec}
                      </Badge>
                    ))}
                </div>
              ) : null}
            </div>

            <Button
              type="button"
              variant="soft"
              size="sm"
              rightIcon={<ArrowRightIcon size={14} />}
              onClick={() => setView("impact")}
            >
              Xem impact khi sửa node này
            </Button>

            <div className="site-stack site-stack--sm">
              <strong className="ce-text-xs">Được gọi bởi ({callerNodes.length})</strong>
              {callerNodes.length === 0 ? (
                <span className="ce-text-muted-sm">Không có caller trực tiếp.</span>
              ) : (
                callerNodes.map(({ node, edge }) => (
                  <button
                    key={`caller-${node.id}`}
                    type="button"
                    className="ce-sandbox-node-row"
                    onClick={() => selectSandboxNode(node.id)}
                  >
                    <span className="site-cluster site-cluster--sm">
                      <ConfidenceDot value={edge.confidence} />
                      <span className="site-mono site-break ce-text-xs">
                        {mcpLabel(node.id) ?? displayName(node)}
                      </span>
                    </span>
                    <span className="site-mono ce-text-muted-xs">
                      L{edge.lines[0] ?? "?"}
                    </span>
                  </button>
                ))
              )}
            </div>

            <div className="site-stack site-stack--sm">
              <strong className="ce-text-xs">Gọi tới ({calleeNodes.length})</strong>
              {calleeNodes.length === 0 ? (
                <span className="ce-text-muted-sm">Không có lời gọi ra ngoài.</span>
              ) : (
                calleeNodes.map(({ node, edge }) => (
                  <button
                    key={`callee-${node.id}`}
                    type="button"
                    className="ce-sandbox-node-row"
                    onClick={() => selectSandboxNode(node.id)}
                  >
                    <span className="site-cluster site-cluster--sm">
                      <ConfidenceDot value={edge.confidence} />
                      <span className="site-mono site-break ce-text-xs">
                        {mcpLabel(node.id) ?? displayName(node)}
                      </span>
                    </span>
                    <span className="site-mono ce-text-muted-xs">
                      L{edge.lines[0] ?? "?"}
                    </span>
                  </button>
                ))
              )}
            </div>

            <div className="site-stack site-stack--sm">
              <strong className="ce-text-xs">Mã nguồn (Sandbox Read-Only)</strong>
              <pre className="ce-sandbox-code">
                {fileLines.map((lineText, idx) => {
                  const lineNo = idx + 1;
                  const highlighted = hlStart > 0 && lineNo >= hlStart && lineNo <= hlEnd;
                  return (
                    <div
                      key={lineNo}
                      className="ce-sandbox-code-line"
                      data-highlight={highlighted ? "true" : undefined}
                    >
                      <span className="ce-sandbox-code-num">{lineNo}</span>
                      <span>{lineText || " "}</span>
                    </div>
                  );
                })}
              </pre>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}

export default CoreBridgePage;
