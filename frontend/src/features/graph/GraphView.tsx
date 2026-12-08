import { useQuery } from "@tanstack/react-query";
import cytoscape, { type Core, type ElementDefinition, type StylesheetJson } from "cytoscape";
import dagre from "cytoscape-dagre";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import type { EdgeKind, Graph, NodeInfo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
  displayName,
  kindLabel,
  mcpLabel,
  splitId,
} from "../../components/common";
import { flakeSvg } from "../../components/ui/snowflake";
import { useTenantPlan } from "../plan/plan";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

let dagreRegistered = false;
if (!dagreRegistered) {
  cytoscape.use(dagre);
  dagreRegistered = true;
}

/** Quá ngưỡng này thì cảnh báo: dagre vẫn vẽ được nhưng khó đọc. */
const LARGE_GRAPH = 250;

/** Các mức độ sâu cho chọn trên giao diện. */
const GRAPH_DEPTHS = [1, 2, 3, 4];

export function GraphView({ repoId, node }: { repoId: string; node: NodeInfo }) {
  // Độ sâu bị kẹp theo gói của workspace (Starter ≤ 3); backend cũng chặn độ sâu vượt gói.
  const maxDepth = Math.min(GRAPH_DEPTHS.length, useTenantPlan().data?.max_depth ?? GRAPH_DEPTHS.length);
  const depth = Math.min(useExplorer((s) => s.graphDepth), maxDepth);
  const minConfidence = useExplorer((s) => s.graphMinConfidence);
  const imports = useExplorer((s) => s.graphImports);
  const inherits = useExplorer((s) => s.graphInherits);
  const overrides = useExplorer((s) => s.graphOverrides);
  const references = useExplorer((s) => s.graphReferences);
  const setGraph = useExplorer((s) => s.setGraph);
  const select = useExplorer((s) => s.select);

  const { data, error, isFetching } = useQuery({
    queryKey: ["graph", repoId, node.id, depth, minConfidence, imports, inherits, overrides, references],
    queryFn: () =>
      api.graph(repoId, node.id, { depth, minConfidence, imports, inherits, overrides, references }),
    placeholderData: (prev) => prev,
  });
  const stale = data !== undefined && data.center.id !== node.id;
  const [showAllFor, setShowAllFor] = useState<string | null>(null);
  const showAll = showAllFor === node.id;
  const trimmed = useMemo<Trimmed | null>(
    () => (data ? (showAll ? { graph: data, hiddenCallers: 0, hiddenCallees: 0 } : trimGraph(data)) : null),
    [data, showAll],
  );
  const hiddenTotal = trimmed ? trimmed.hiddenCallers + trimmed.hiddenCallees : 0;

  return (
    <section className="graph-pane" aria-label="Đồ thị gọi hàm">
      <div className="toolbar">
        <Segmented
          label="Độ sâu"
          value={depth}
          options={GRAPH_DEPTHS.filter((d) => d <= maxDepth).map((d) => ({
            value: d,
            label: String(d),
            title: `${d} bước gọi`,
          }))}
          onChange={(d) => setGraph({ graphDepth: d })}
        />
        <Segmented
          label="Tin cậy"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={(v) => setGraph({ graphMinConfidence: v })}
        />
        <label className="check" title="Thêm cạnh file import file (chỉ có ý nghĩa khi chọn file)">
          <input type="checkbox" checked={imports} onChange={(e) => setGraph({ graphImports: e.target.checked })} />
          Import
        </label>
        <label className="check" title="Thêm cạnh INHERITS: class kế thừa class hoặc interface trong repo">
          <input type="checkbox" checked={inherits} onChange={(e) => setGraph({ graphInherits: e.target.checked })} />
          Kế thừa
        </label>
        <label
          className="check"
          title="Thêm cạnh OVERRIDES: method ghi đè hoặc cài đặt method của lớp cha, interface (Java, TS, C#, Go). Impact và trace đi qua cạnh này."
        >
          <input type="checkbox" checked={overrides} onChange={(e) => setGraph({ graphOverrides: e.target.checked })} />
          Ghi đè
        </label>
        <label
          className="check"
          title="Thêm cạnh REFERENCES: hàm được truyền như giá trị (callback). Không phải lời gọi trực tiếp."
        >
          <input
            type="checkbox"
            checked={references}
            onChange={(e) => setGraph({ graphReferences: e.target.checked })}
          />
          Tham chiếu
        </label>
        <span className="spacer" />
        {data && !stale && (
          <span className="muted small">
            {data.nodes.length} node · {data.edges.length} cạnh
          </span>
        )}
        {isFetching && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>
      {error ? (
        <ErrorBox error={error} />
      ) : !data || !trimmed ? (
        <div className="graph-frame">
          <Spinner />
        </div>
      ) : (
        <>
          {hiddenTotal > 0 && (
            <div className="callout callout-info">
              Đang gộp {hiddenTotal} node để đồ thị dễ đọc (giữ {MAX_SIDE} node mỗi phía, ưu tiên tin cậy cao). Danh
              sách đầy đủ ở panel bên phải.{" "}
              <button className="link" onClick={() => setShowAllFor(node.id)}>
                Hiện tất cả
              </button>
            </div>
          )}
          {showAll && data.nodes.length > LARGE_GRAPH && (
            <div className="callout callout-warn">
              {data.nodes.length} node: đồ thị lớn, nên giảm độ sâu hoặc chỉ xem cạnh tin cậy cao.{" "}
              <button className="link" onClick={() => setShowAllFor(null)}>
                Gộp lại
              </button>
            </div>
          )}
          <CytoscapeGraph trimmed={trimmed} dimmed={stale} onSelect={select} />
        </>
      )}
    </section>
  );
}

/** Loại cạnh không phải lời gọi, chỉ hiện trong chú thích khi đồ thị có cạnh đó. */
const EXTRA_EDGE_LEGEND: { kind: EdgeKind; label: string; title: string }[] = [
  { kind: "IMPORTS", label: "import", title: "IMPORTS: file import file" },
  { kind: "INHERITS", label: "kế thừa", title: "INHERITS: class kế thừa class hoặc interface trong repo" },
  {
    kind: "OVERRIDES",
    label: "ghi đè",
    title: "OVERRIDES: method ghi đè hoặc cài đặt method của lớp cha, interface",
  },
  { kind: "REFERENCES", label: "tham chiếu", title: "REFERENCES: hàm được truyền như giá trị, không phải lời gọi" },
];

function Legend({ contains, mcp, kinds }: { contains: boolean; mcp: boolean; kinds: Set<string> }) {
  return (
    <div className="graph-legend" aria-label="Chú thích">
      <span>
        <KindBadge kind="function" /> hàm
      </span>
      <span>
        <KindBadge kind="method" /> method
      </span>
      <span>
        <KindBadge kind="class" /> class
      </span>
      <span>
        <KindBadge kind="file" /> file
      </span>
      {mcp && (
        <span title="Node ảo: nơi gọi call_tool / read_resource / get_prompt → node → hàm đăng ký với server MCP">
          <KindBadge kind="mcp" /> MCP
        </span>
      )}
      <span className="lg-gap" />
      <span>
        <i className="lg-line high" /> cao
      </span>
      <span>
        <i className="lg-line medium" /> vừa
      </span>
      <span>
        <i className="lg-line low" /> thấp
      </span>
      {EXTRA_EDGE_LEGEND.filter((x) => kinds.has(x.kind)).map((x) => (
        <span key={x.kind} title={x.title}>
          <i className={`lg-line ${x.kind}`} /> {x.label}
        </span>
      ))}
      {contains && (
        <span title="File chứa hàm, class chứa method: không phải lời gọi">
          <i className="lg-line contains" /> chứa
        </span>
      )}
    </div>
  );
}

let colorProbe: CanvasRenderingContext2D | null | undefined;

/** Đổi màu CSS bất kỳ (kể cả oklch) sang rgb/rgba, vì Cytoscape không hiểu oklch. */
function toRgb(color: string): string {
  if (!color || /^(#|rgb|hsl)/i.test(color)) return color;
  if (colorProbe === undefined) {
    const canvas = document.createElement("canvas");
    canvas.width = 1;
    canvas.height = 1;
    colorProbe = canvas.getContext("2d", { willReadFrequently: true });
  }
  if (!colorProbe) return color;
  colorProbe.clearRect(0, 0, 1, 1);
  colorProbe.fillStyle = color;
  colorProbe.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = colorProbe.getImageData(0, 0, 1, 1).data;
  return a === 255 ? `rgb(${r}, ${g}, ${b})` : `rgba(${r}, ${g}, ${b}, ${(a / 255).toFixed(3)})`;
}

function cssVar(name: string): string {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return name === "--font" ? raw : toRgb(raw);
}

function buildStyle(): StylesheetJson {
  const v = (n: string) => cssVar(n);
  const kindStyle = (kind: string) => ({
    selector: `node.${kind}`,
    style: { "background-color": v(`--kind-${kind}-bg`), "border-color": v(`--kind-${kind}`) },
  });
  return [
    {
      selector: "node",
      style: {
        label: "data(label)",
        "text-wrap": "wrap",
        "text-max-width": "260px",
        "font-size": 12,
        "font-family": cssVar("--font"),
        color: v("--text"),
        "text-valign": "center",
        "text-halign": "center",
        shape: "round-rectangle",
        width: "data(w)",
        height: "data(h)",
        "background-color": v("--surface"),
        "border-width": 1.5,
        "border-color": v("--border-strong"),
        "transition-property": "opacity",
        "transition-duration": 120,
      },
    },
    kindStyle("class"),
    kindStyle("function"),
    kindStyle("method"),
    kindStyle("file"),
    kindStyle("mcp"),
    {
      selector: "node.center",
      style: {
        "background-color": v("--accent"),
        "border-color": v("--accent"),
        color: v("--on-accent"),
        "font-weight": "bold",
        "border-width": 2,
        // Nút đang chọn: bông tuyết chìm sau tên và vòng sáng mờ quanh nút.
        "background-image": `data:image/svg+xml;utf8,${encodeURIComponent(flakeSvg(v("--on-accent")))}`,
        // Cỡ cố định lớn hơn chiều cao nút: nhánh bông tuyết lộ ra như hoa văn sau tên hàm.
        "background-image-opacity": 0.35,
        "background-fit": "none",
        "background-clip": "node",
        "background-width": "56px",
        "background-height": "56px",
        "underlay-color": v("--accent"),
        "underlay-padding": 7,
        "underlay-opacity": 0.22,
        "underlay-shape": "round-rectangle",
      },
    },
    { selector: "node.member", style: { "border-width": 2, "border-color": v("--accent") } },
    { selector: "node.hover", style: { "border-width": 2.5, "border-color": v("--accent") } },
    {
      selector: "edge",
      style: {
        width: 1.6,
        "curve-style": "bezier",
        "target-arrow-shape": "triangle",
        "line-color": v("--edge"),
        "target-arrow-color": v("--edge"),
        "arrow-scale": 0.9,
        "transition-property": "opacity",
        "transition-duration": 120,
      },
    },
    { selector: "edge.medium", style: { "line-style": "dashed", "line-dash-pattern": [6, 4] } },
    { selector: "edge.low", style: { "line-style": "dotted", "line-color": v("--edge-weak"), "target-arrow-color": v("--edge-weak") } },
    { selector: "edge.IMPORTS", style: { "line-color": v("--kind-file"), "target-arrow-color": v("--kind-file"), width: 1 } },
    {
      selector: "edge.INHERITS",
      style: { "line-color": v("--kind-class"), "target-arrow-color": v("--kind-class"), "target-arrow-fill": "hollow" },
    },
    {
      selector: "edge.OVERRIDES",
      style: {
        "line-color": v("--kind-class"),
        "target-arrow-color": v("--kind-class"),
        "target-arrow-fill": "hollow",
        "line-style": "dashed",
        "line-dash-pattern": [3, 3],
      },
    },
    {
      selector: "edge.REFERENCES",
      style: {
        "line-color": v("--kind-function"),
        "target-arrow-color": v("--kind-function"),
        "target-arrow-shape": "vee",
        "line-style": "dotted",
      },
    },
    { selector: "edge.in", style: { "line-color": v("--edge-in"), "target-arrow-color": v("--edge-in"), width: 2.2 } },
    { selector: "edge.out", style: { "line-color": v("--edge-out"), "target-arrow-color": v("--edge-out"), width: 2.2 } },
    {
      selector: "node.summary",
      style: {
        "background-color": v("--hover"),
        "border-style": "dashed",
        "border-color": v("--border-strong"),
        color: v("--muted"),
        "font-style": "italic",
      },
    },
    { selector: "edge.summary", style: { "line-style": "dashed", "line-color": v("--edge-weak"), "target-arrow-color": v("--edge-weak") } },
    // Quan hệ chứa (file > hàm, class > method), không phải lời gọi: đặt sau các rule `edge`
    // vì rule sau ghi đè rule trước (đặt trước thì bị rule `edge` thêm mũi tên, trông như
    // cạnh gọi). Nét đứt dài, xám nhạt, không mũi tên để khác cả ba mức tin cậy.
    {
      selector: "edge.contains",
      style: {
        width: 1,
        "line-style": "dashed",
        "line-dash-pattern": [10, 6],
        "line-color": v("--border-strong"),
        "target-arrow-shape": "none",
        "curve-style": "straight",
        opacity: 0.7,
      },
    },
    { selector: ".faded", style: { opacity: 0.15 } },
  ];
}

/** Số node tối đa mỗi phía (nơi gọi / được gọi) của node trung tâm trước khi gộp. */
const MAX_SIDE = 15;
const CONF_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 };

interface Trimmed {
  graph: Graph;
  hiddenCallers: number;
  hiddenCallees: number;
}

/** Hàm được gọi từ rất nhiều nơi làm dagre xếp hàng trăm node một cột, không đọc được.
 *  Giữ MAX_SIDE node mỗi phía (ưu tiên tin cậy cao, rồi theo tên), bỏ phần còn lại cùng
 *  các node chỉ nối qua chúng. Danh sách đầy đủ vẫn ở panel bên phải. */
function trimGraph(graph: Graph): Trimmed {
  // Phần trung tâm: node đang chọn, và với class/file thì cả các method/hàm bên trong.
  const inside = new Set(graph.members);
  const side = (pick: "source" | "target", other: "source" | "target") => {
    const best = new Map<string, number>();
    for (const e of graph.edges) {
      if (!inside.has(e[other]) || inside.has(e[pick])) continue;
      const r = CONF_RANK[e.confidence ?? "low"];
      best.set(e[pick], Math.min(best.get(e[pick]) ?? 9, r));
    }
    return [...best.entries()].sort((a, b) => a[1] - b[1] || a[0].localeCompare(b[0])).map(([id]) => id);
  };
  const callers = side("source", "target");
  const callees = side("target", "source");
  const hidden = new Set([...callers.slice(MAX_SIDE), ...callees.slice(MAX_SIDE)]);
  if (hidden.size === 0) return { graph, hiddenCallers: 0, hiddenCallees: 0 };

  const edges = graph.edges.filter((e) => !hidden.has(e.source) && !hidden.has(e.target));
  // Bỏ cả node chỉ còn nối được qua node đã ẩn (khi độ sâu > 1); luôn giữ phần trung tâm.
  const linked = new Set(inside);
  for (const e of edges) {
    linked.add(e.source);
    linked.add(e.target);
  }
  const nodes = graph.nodes.filter((n) => linked.has(n.id) && !hidden.has(n.id));
  const keep = new Set(nodes.map((n) => n.id));
  return {
    graph: { ...graph, nodes, edges: edges.filter((e) => keep.has(e.source) && keep.has(e.target)) },
    hiddenCallers: Math.max(0, callers.length - MAX_SIDE),
    hiddenCallees: Math.max(0, callees.length - MAX_SIDE),
  };
}

function summaryNode(id: string, text: string): ElementDefinition {
  return { data: { id, label: text, w: text.length * 6.6 + 28, h: 30 }, classes: "summary" };
}

function toElements({ graph, hiddenCallers, hiddenCallees }: Trimmed): ElementDefinition[] {
  const centerFile = splitId(graph.center.id).file;
  const inside = new Set(graph.members);
  const present = new Set(graph.nodes.map((n) => n.id));
  // Cạnh tự gọi (đệ quy) không vẽ: vòng lặp bị node rộng che mất. Đánh dấu ↻ trên node.
  const selfCalls = new Set(graph.edges.filter((e) => e.source === e.target).map((e) => e.source));
  const nodes: ElementDefinition[] = graph.nodes.map((n) => {
    const { file } = splitId(n.id);
    // Node ở file khác: thêm tên file ở dòng dưới để biết nằm đâu.
    const where = n.qualname && file !== centerFile ? `\n${baseName(file)}` : "";
    // Node MCP ảo hiện cả loại ("tool: get_weather") để không lẫn với hàm cùng tên.
    const name = mcpLabel(n.id) ?? displayName(n);
    const label = name + (selfCalls.has(n.id) ? " ↻" : "") + where;
    const lines = label.split("\n");
    // Kích thước node theo nhãn (ước lượng 7 px mỗi ký tự ở cỡ chữ 12).
    const w = Math.min(280, Math.max(...lines.map((l) => l.length)) * 7 + 24);
    const h = lines.length * 16 + 16;
    const role = n.id === graph.center.id ? " center" : inside.has(n.id) ? " member" : "";
    return { data: { id: n.id, label, w, h }, classes: `${n.kind}${role}` };
  });
  // Quan hệ chứa trong phần trung tâm (class > method, file > hàm): nét chấm, không mũi tên.
  const contains: ElementDefinition[] = graph.nodes
    .filter((n) => n.id !== graph.center.id && inside.has(n.id) && n.parent_id && present.has(n.parent_id))
    .map((n) => ({
      data: { id: `CONTAINS:${n.parent_id}->${n.id}`, source: n.parent_id as string, target: n.id },
      classes: "contains",
    }));
  const edges: ElementDefinition[] = graph.edges
    .filter((e) => e.source !== e.target)
    .map((e) => {
      const dir =
        inside.has(e.target) && !inside.has(e.source) ? "in" : inside.has(e.source) && !inside.has(e.target) ? "out" : "";
      return {
        data: { id: `${e.kind}:${e.source}->${e.target}`, source: e.source, target: e.target },
        classes: [e.kind, e.confidence ?? "", dir].filter(Boolean).join(" "),
      };
    });
  const extra: ElementDefinition[] = [];
  const c = graph.center.id;
  if (hiddenCallers > 0) {
    extra.push(summaryNode("__more_callers", `+${hiddenCallers} nơi gọi khác`));
    extra.push({ data: { id: "__e_callers", source: "__more_callers", target: c }, classes: "summary" });
  }
  if (hiddenCallees > 0) {
    extra.push(summaryNode("__more_callees", `+${hiddenCallees} hàm được gọi khác`));
    extra.push({ data: { id: "__e_callees", source: c, target: "__more_callees" }, classes: "summary" });
  }
  return [...nodes, ...contains, ...edges, ...extra];
}

interface Hover {
  node: NodeInfo;
  callers: number;
  callees: number;
}

function CytoscapeGraph({
  trimmed,
  dimmed,
  onSelect,
}: {
  trimmed: Trimmed;
  dimmed: boolean;
  onSelect: (id: string) => void;
}) {
  const graph = trimmed.graph;
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const byIdRef = useRef(new Map<string, NodeInfo>());
  const elements = useMemo(() => toElements(trimmed), [trimmed]);
  const [theme, setTheme] = useState(0);
  const [hover, setHover] = useState<Hover | null>(null);

  byIdRef.current = new Map(graph.nodes.map((n) => [n.id, n]));

  useEffect(() => {
    const onChange = () => setTheme((t) => t + 1);
    const media =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-color-scheme: dark)")
        : null;
    media?.addEventListener?.("change", onChange);

    const observer =
      typeof MutationObserver !== "undefined"
        ? new MutationObserver((mutations) => {
            // data-palette đổi (Dracula, Nord...) cũng đổi màu mà data-theme không đổi.
            if (mutations.some((m) => m.attributeName === "data-theme" || m.attributeName === "data-palette")) {
              onChange();
            }
          })
        : null;
    observer?.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "data-palette"],
    });

    return () => {
      media?.removeEventListener?.("change", onChange);
      observer?.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!containerRef.current) return;
    const cy = cytoscape({ container: containerRef.current, minZoom: 0.15, maxZoom: 2.5 });
    cy.on("tap", "node", (evt) => {
      const id: string = evt.target.id();
      if (!id.startsWith("__")) onSelectRef.current(id); // node tóm tắt "+N khác" không bấm được
    });
    cy.on("mouseover", "node", (evt) => {
      const n = evt.target;
      const hood = n.closedNeighborhood();
      cy.elements().not(hood).addClass("faded");
      n.addClass("hover");
      const info = byIdRef.current.get(n.id());
      if (info) {
        // Chỉ đếm cạnh gọi: đường "chứa" (file > hàm) không phải nơi gọi.
        const calls = (edges: cytoscape.EdgeCollection) => edges.not(".contains");
        setHover({
          node: info,
          callers: calls(n.incomers("edge")).sources().length,
          callees: calls(n.outgoers("edge")).targets().length,
        });
      }
      if (containerRef.current) containerRef.current.style.cursor = "pointer";
    });
    cy.on("mouseout", "node", (evt) => {
      cy.elements().removeClass("faded");
      evt.target.removeClass("hover");
      setHover(null);
      if (containerRef.current) containerRef.current.style.cursor = "";
    });
    cyRef.current = cy;
    // Khung đổi cỡ (ẩn/hiện cột, kéo thanh chia, đổi cỡ cửa sổ): vẽ lại cho vừa khung mới.
    // Chờ 150 ms để không fit liên tục trong lúc đang kéo.
    let timer = 0;
    const observer = new ResizeObserver(() => {
      cy.resize();
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fit(cy), 150);
    });
    observer.observe(containerRef.current);
    return () => {
      window.clearTimeout(timer);
      observer.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  useEffect(() => {
    cyRef.current?.style(buildStyle());
  }, [theme]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    setHover(null);
    cy.batch(() => {
      cy.elements().remove();
      cy.add(elements);
    });
    cy.style(buildStyle());
    cy.resize();
    const layout = { name: "dagre", rankDir: "LR", nodeSep: 18, rankSep: 90, padding: 24 };
    cy.layout(layout as cytoscape.LayoutOptions).run();
    fit(cy);
  }, [elements]);

  const zoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  };
  const focusCenter = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({ center: { eles: cy.getElementById(graph.center.id) }, zoom: Math.max(cy.zoom(), 1) }, { duration: 200 });
  };

  return (
    <div className={`graph-frame${dimmed ? " dimmed" : ""}`}>
      <div ref={containerRef} className="cy" role="img" aria-label={`Đồ thị quanh ${graph.center.id}`} />
      <div className="graph-hint" aria-hidden>
        <span>← nơi gọi</span>
        <span>được gọi →</span>
      </div>
      {hover && <HoverCard hover={hover} />}
      <div className="graph-controls">
        <button className="icon-btn" onClick={() => zoom(1.25)} title="Phóng to" aria-label="Phóng to">
          +
        </button>
        <button className="icon-btn" onClick={() => zoom(0.8)} title="Thu nhỏ" aria-label="Thu nhỏ">
          −
        </button>
        <button
          className="icon-btn"
          onClick={() => cyRef.current?.fit(undefined, 36)}
          title="Vừa khung"
          aria-label="Vừa khung"
        >
          ⤢
        </button>
        <button className="icon-btn" onClick={focusCenter} title="Về node đang chọn" aria-label="Về node đang chọn">
          ◎
        </button>
      </div>
      <Legend
        contains={elements.some((e) => e.classes === "contains")}
        mcp={graph.nodes.some((n) => n.kind === "mcp")}
        kinds={new Set(graph.edges.map((e) => e.kind))}
      />
    </div>
  );
}

/** Vừa khung, nhưng giữ chữ đọc được: đồ thị nhỏ không phóng quá 1,3; đồ thị lớn không thu
 *  quá 0,55 mà căn giữa (node trung tâm nằm giữa theo chiều dọc do dagre xếp đối xứng).
 *  Kéo để xem phần còn lại, hoặc bấm "Vừa khung". */
function fit(cy: Core) {
  cy.fit(undefined, 36);
  if (cy.zoom() > 1.3) {
    cy.zoom(1.3);
    cy.center();
  } else if (cy.zoom() < 0.55) {
    cy.zoom(0.55);
    cy.center();
  }
}

function HoverCard({ hover }: { hover: Hover }) {
  const { node, callers, callees } = hover;
  return (
    <div className="hover-card" role="tooltip">
      <div className="hover-title">
        <KindBadge kind={node.kind} /> {displayName(node)}
      </div>
      <div className="muted small mono">
        {node.path}
        {node.line !== null && node.qualname && `:${node.line}–${node.end_line}`}
      </div>
      <div className="small">
        {kindLabel(node.kind)} · {callers} nơi gọi · gọi {callees} hàm (trong khung này)
      </div>
      <div className="muted small">Bấm để xem node này</div>
    </div>
  );
}
