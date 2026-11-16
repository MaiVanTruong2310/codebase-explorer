// Kiểu dữ liệu khớp với backend/src/explorer/api/schemas.py.

/** "mcp": node ảo cho một tool, resource hoặc prompt MCP, id `mcp:<loại>:<khóa>` (nối
 *  `call_tool("x")` với hàm `@mcp.tool()`, `read_resource("uri")` với `@mcp.resource("uri")`...). */
export type NodeKind = "directory" | "file" | "class" | "function" | "method" | "mcp";
export type Confidence = "high" | "medium" | "low";
export type EdgeKind = "CALLS" | "IMPORTS" | "MCP_CALLS" | "DISPATCHES";

export interface Me {
  id: string;
  email: string;
  role: string;
  tenant_id: string;
  auth: "test-account";
}

export interface RepoStats {
  python_files: number;
  parse_error_files: string[];
  nodes: Partial<Record<NodeKind, number>>;
  edges: Partial<Record<EdgeKind, number>>;
  refs: number;
  call_edges_by_confidence: Partial<Record<Confidence, number>>;
}

export interface Repo {
  id: string;
  name: string;
  status: "pending" | "scanning" | "ready" | "failed";
  error: string | null;
  stats: RepoStats | null;
  scanned_at: string | null;
  created_at: string;
}

export interface NodeInfo {
  id: string;
  kind: NodeKind;
  name: string;
  path: string;
  parent_id: string | null;
  qualname: string | null;
  line: number | null;
  end_line: number | null;
  has_error: boolean;
  has_children: boolean | null;
  /** Tên decorator, không kèm đối số: ["mcp.tool"]. */
  decorators: string[];
  /** Decorator có thể đăng ký hàm cho framework gọi (lời gọi đó không có trong đồ thị). */
  entry_decorator: string | null;
}

export interface EdgeInfo {
  source: string;
  target: string;
  kind: EdgeKind;
  confidence: Confidence | null;
  lines: number[];
}

export interface RefInfo {
  source: string;
  line: number;
  name: string;
  via: string;
  candidates: string[];
}

export interface Graph {
  center: NodeInfo;
  /** center và các node con được tính làm điểm xuất phát (class, file); với hàm chỉ có center. */
  members: string[];
  nodes: NodeInfo[];
  edges: EdgeInfo[];
  refs: RefInfo[];
}

export interface Impact {
  root: NodeInfo;
  depth: number;
  min_confidence: Confidence;
  changed_count: number;
  affected_total: number;
  affected: { node: NodeInfo; distance: number }[];
  possible_refs_total: number;
  possible_refs: RefInfo[];
  truncated: boolean;
}

export interface Code {
  path: string;
  start_line: number;
  end_line: number;
  text: string;
  truncated: boolean;
}
