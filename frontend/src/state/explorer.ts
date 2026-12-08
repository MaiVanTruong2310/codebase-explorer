import { create } from "zustand";
import type { Confidence } from "../api/types";

export type View = "graph" | "impact" | "tests" | "neighbors" | "trace" | "overview" | "history";

const VALID_VIEWS = new Set<View>(["graph", "impact", "tests", "neighbors", "trace", "overview", "history"]);

function parseView(raw: string | null): View {
  return raw !== null && VALID_VIEWS.has(raw as View) ? (raw as View) : "graph";
}

/** Các node chứa `id` theo thứ tự từ ngoài vào (suy từ id, không cần gọi API).
 *  "pkg/a.py::Foo.bar" -> [".", "pkg", "pkg/a.py", "pkg/a.py::Foo"] */
export function ancestors(id: string): string[] {
  // Node MCP ảo ("mcp:resource:server://info") không nằm trong cây; khóa có "/" không phải thư mục.
  if (id.startsWith("mcp:")) return ["."];
  const [file, qualname] = id.split("::");
  const parts = file.split("/");
  const out = ["."];
  for (let i = 1; i < parts.length; i++) out.push(parts.slice(0, i).join("/"));
  if (qualname !== undefined) {
    out.push(file);
    const names = qualname.split(".");
    for (let i = 1; i < names.length; i++) out.push(`${file}::${names.slice(0, i).join(".")}`);
  }
  return out;
}

/** Một mục trong lịch sử điều hướng (khớp một mục lịch sử của trình duyệt). */
export interface NavEntry {
  repoId: string | null;
  nodeId: string | null;
  view: View;
}

interface ExplorerState {
  repoId: string | null;
  nodeId: string | null;
  view: View;
  expanded: Set<string>;
  /** Vị trí hiện tại trong lịch sử của ứng dụng (0 = trang mở đầu tiên). */
  navIdx: number;
  /** Các mục đã đi qua, theo vị trí; null nếu chưa biết (trang được tải lại giữa chừng). */
  navTrail: (NavEntry | null)[];
  graphDepth: number;
  graphMinConfidence: Confidence;
  graphImports: boolean;
  /** Kèm cạnh không phải lời gọi vào đồ thị: kế thừa, ghi đè, hàm truyền như giá trị. */
  graphInherits: boolean;
  graphOverrides: boolean;
  graphReferences: boolean;
  impactDepth: number;
  impactMinConfidence: Confidence;
  /** Impact, tests-for, trace đi qua cạnh OVERRIDES (tham số follow_overrides của backend). */
  followOverrides: boolean;

  openRepo: (repoId: string | null) => void;
  /** Về trạng thái ban đầu (đăng xuất, đổi người dùng hay workspace). */
  reset: () => void;
  /** Chọn node; `view` đổi luôn tab trong cùng một lần cập nhật (một mục lịch sử). */
  select: (nodeId: string | null, view?: View) => void;
  toggle: (nodeId: string) => void;
  collapseAll: () => void;
  setView: (view: View) => void;
  setGraph: (
    o: Partial<
      Pick<
        ExplorerState,
        | "graphDepth"
        | "graphMinConfidence"
        | "graphImports"
        | "graphInherits"
        | "graphOverrides"
        | "graphReferences"
      >
    >,
  ) => void;
  setImpact: (
    o: Partial<Pick<ExplorerState, "impactDepth" | "impactMinConfidence" | "followOverrides">>,
  ) => void;
}

/** Trạng thái ban đầu; hàm để mỗi lần có `Set` mới (không dùng chung giữa các lần reset). */
function initialState() {
  return {
    repoId: null,
    nodeId: null,
    view: "graph" as View,
    expanded: new Set<string>(),
    navIdx: 0,
    navTrail: [] as (NavEntry | null)[],
    graphDepth: 1,
    graphMinConfidence: "low" as Confidence,
    graphImports: false,
    graphInherits: false,
    graphOverrides: false,
    graphReferences: false,
    impactDepth: 5,
    impactMinConfidence: "medium" as Confidence,
    followOverrides: true,
  };
}

export const useExplorer = create<ExplorerState>()((set) => ({
  ...initialState(),

  reset: () => set(initialState()),
  openRepo: (repoId) => set({ repoId, nodeId: null, expanded: new Set(), view: "graph" }),
  select: (nodeId, view) =>
    set((s) => {
      const tab = view ?? s.view;
      if (nodeId === null) return { nodeId, view: tab };
      // Mở sẵn các thư mục, file, class chứa node để cây hiện đúng chỗ.
      const expanded = new Set(s.expanded);
      for (const a of ancestors(nodeId)) expanded.add(a);
      return { nodeId, expanded, view: tab };
    }),
  toggle: (nodeId) =>
    set((s) => {
      const expanded = new Set(s.expanded);
      if (expanded.has(nodeId)) expanded.delete(nodeId);
      else expanded.add(nodeId);
      return { expanded };
    }),
  collapseAll: () => set({ expanded: new Set() }),
  setView: (view) => set({ view }),
  setGraph: (o) => set(o),
  setImpact: (o) => set(o),
}));

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function safeDecode(raw: string): string | null {
  try {
    return decodeURIComponent(raw);
  } catch {
    return null; // chuỗi % sai: decodeURIComponent ném URIError
  }
}

/** Đồng bộ repo, node, view với URL hash để tải lại trang hay chia sẻ link vẫn giữ chỗ.
 *  Dạng: #/repo/<id>?node=<id>&view=impact */
export function syncWithHash(): () => void {
  // Đang áp dụng hash vào state: không ghi ngược ra URL, nếu không các trạng thái trung gian
  // (đã đổi node nhưng chưa đổi view) bị đẩy vào lịch sử và nút Back về sai chỗ.
  let applying = false;
  const read = () => {
    const match = window.location.hash.match(/^#\/repo\/([^?]+)(?:\?(.*))?$/);
    const state = useExplorer.getState();
    applying = true;
    try {
      if (!match) {
        if (state.repoId !== null) state.openRepo(null);
        return;
      }
      const params = new URLSearchParams(match[2] ?? "");
      const repoId = safeDecode(match[1]);
      if (repoId === null || !UUID_RE.test(repoId)) {
        // Hash không phải id repo hợp lệ (gõ tay, link hỏng hoặc cố ý): bỏ qua, không gọi API.
        if (state.repoId !== null) state.openRepo(null);
        return;
      }
      if (state.repoId !== repoId) state.openRepo(repoId);
      const node = params.get("node");
      const view: View = parseView(params.get("view"));
      if (node !== useExplorer.getState().nodeId) useExplorer.getState().select(node, view);
      else useExplorer.getState().setView(view);
    } finally {
      applying = false;
    }
  };
  const write = (s: ExplorerState) => {
    let hash = "";
    if (s.repoId) {
      const params = new URLSearchParams();
      if (s.nodeId) params.set("node", s.nodeId);
      if (s.view !== "graph") params.set("view", s.view);
      const qs = params.toString();
      hash = `#/repo/${encodeURIComponent(s.repoId)}${qs ? `?${qs}` : ""}`;
    }
    if (hash !== window.location.hash) {
      window.history.pushState(null, "", hash || window.location.pathname);
    }
  };
  const entryOf = (s: ExplorerState): NavEntry => ({ repoId: s.repoId, nodeId: s.nodeId, view: s.view });
  /** Ghi mục hiện tại vào navTrail ở vị trí idx (giữ nguyên các mục khác). */
  const remember = (idx: number) => {
    const s = useExplorer.getState();
    const trail = s.navTrail.slice();
    trail[idx] = entryOf(s);
    useExplorer.setState({ navIdx: idx, navTrail: trail });
  };
  const navIdxOf = (state: unknown): number => {
    const idx = (state as { navIdx?: unknown } | null)?.navIdx;
    return typeof idx === "number" && idx >= 0 ? idx : 0;
  };
  const onPop = (e: PopStateEvent) => {
    read();
    remember(navIdxOf(e.state));
  };

  read();
  // Trang tải lại giữa chừng: trình duyệt vẫn giữ các mục trước, chỉ là không biết tên.
  const startIdx = navIdxOf(window.history.state);
  window.history.replaceState({ navIdx: startIdx }, "", window.location.href);
  remember(startIdx);
  window.addEventListener("popstate", onPop);
  const unsubscribe = useExplorer.subscribe((s, prev) => {
    if (applying) return;
    if (s.repoId === prev.repoId && s.nodeId === prev.nodeId && s.view === prev.view) return;
    const before = window.location.hash;
    write(s);
    if (window.location.hash !== before) {
      // Mục mới: bỏ các mục "tiến tới" cũ, giống trình duyệt.
      const idx = s.navIdx + 1;
      window.history.replaceState({ navIdx: idx }, "", window.location.href);
      const trail = s.navTrail.slice(0, idx);
      trail[idx] = entryOf(s);
      useExplorer.setState({ navIdx: idx, navTrail: trail });
    }
  });
  return () => {
    window.removeEventListener("popstate", onPop);
    unsubscribe();
  };
}

/** Quay lại / tiến tới trong lịch sử của ứng dụng (dùng lịch sử trình duyệt, không ra khỏi app). */
export function goBack(): void {
  if (useExplorer.getState().navIdx > 0) window.history.back();
}

export function goForward(): void {
  const s = useExplorer.getState();
  if (s.navIdx < s.navTrail.length - 1) window.history.forward();
}
