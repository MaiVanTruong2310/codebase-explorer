// Kiểu dữ liệu khớp với backend/src/explorer/api/schemas.py.

/** "mcp": node ảo cho một tool, resource hoặc prompt MCP, id `mcp:<loại>:<khóa>` (nối
 *  `call_tool("x")` với hàm `@mcp.tool()`, `read_resource("uri")` với `@mcp.resource("uri")`...). */
export type NodeKind = "directory" | "file" | "class" | "function" | "method" | "mcp";
export type Confidence = "high" | "medium" | "low";
export type EdgeKind =
  | "CALLS"
  | "IMPORTS"
  | "MCP_CALLS"
  | "DISPATCHES"
  | "USES_FIXTURE"
  | "INHERITS"
  /** Method override / cài đặt method của lớp cha hoặc interface (Java, TS, C#, Go); impact,
   *  trace đi theo cạnh này. */
  | "OVERRIDES"
  | "REFERENCES";

/** GET /api/me. Đầy đủ trường xem `RemoteMe` trong features/auth/authStore.ts. */
export interface Me {
  id: string;
  email: string;
  role: string;
  tenant_id: string;
  /** session: đăng nhập thật bằng cookie; test-account: chạy dưới tài khoản test. */
  auth: "session" | "test-account";
}

/** Khớp `core.plans.PlanId` ở backend. */
export type ApiPlanId = "starter" | "pro" | "teams" | "enterprise";

/** Tính năng phân tích nâng cao, khớp `core.plans.Feature`. */
export type PlanFeature = "impact" | "tests_for" | "trace" | "architecture" | "dead_code";

/** GET/PUT /tenant/plan: gói của workspace và hạn mức đang áp. */
export interface TenantPlan {
  plan: ApiPlanId;
  name: string;
  /** null: không giới hạn */
  max_repos: number | null;
  max_files: number;
  max_depth: number;
  features: PlanFeature[];
  repo_count: number;
  /** Số seat của gói; null: không giới hạn. */
  max_members: number | null;
  /** Thành viên (kể cả đang bị khoá) + lời mời đang chờ. */
  seats_used: number;
  /** Gói có kết nối MCP (Starter không có). */
  mcp_enabled: boolean;
  /** Gói có phân quyền theo repo (Teams, Enterprise). */
  repo_access: boolean;
  /** Ngày đăng ký gói hiện tại (giữ nguyên qua các lần gia hạn); null với Starter. */
  plan_started_at: string | null;
  /** Hết kỳ đã trả; null: gói không có kỳ hạn. */
  plan_expires_at: string | null;
  /** Hạn chót gia hạn (hết hạn + grace_days); quá mốc này workspace về Starter. */
  renew_by: string | null;
  grace_days: number;
  plan_cycle: BillingCycleId | null;
  /** Số seat đã trả (Teams). */
  plan_seats: number | null;
  /** Gói hiện tại tự gia hạn được bằng chuyển khoản (Pro, Teams). */
  renewable: boolean;
  workspace_created_at: string | null;
}

export type BillingCycleId = "monthly" | "annual";
export type PlanRequestStatus = "pending" | "approved" | "rejected" | "cancelled";

/** Thông tin chuyển khoản VietQR của yêu cầu đang chờ (khớp `PaymentOut`). */
export interface PlanPayment {
  bank_bin: string;
  bank_name: string;
  account_no: string;
  account_name: string;
  amount_vnd: number;
  /** Nội dung chuyển khoản; phải ghi đúng để Operator đối chiếu. */
  memo: string;
  qr_payload: string;
  /** Ảnh QR dạng data URI SVG. */
  qr_svg: string;
}

/** Yêu cầu nâng gói (khớp `PlanRequestOut`); chỉ Operator duyệt mới đổi gói. */
export interface PlanRequest {
  id: string;
  from_plan: ApiPlanId;
  to_plan: ApiPlanId;
  cycle: BillingCycleId;
  seats: number;
  amount_vnd: number;
  reference: string;
  status: PlanRequestStatus;
  operator_note: string | null;
  created_at: string;
  decided_at: string | null;
  /** renewal: gia hạn cùng gói; upgrade: lên gói cao hơn. */
  kind: "upgrade" | "renewal";
  /** Kỳ được cấp khi Operator duyệt. */
  period_start: string | null;
  period_end: string | null;
  payment: PlanPayment | null;
}

/** Đã có tài khoản nhận tiền chưa (khớp `BillingStatusOut`); chưa thì không tạo được QR. */
export interface BillingStatus {
  available: boolean;
}

/** Tài khoản nhận tiền in trên mã VietQR (khớp `BillingPayeeOut` ở api/routers/ops.py). */
export interface BillingPayee {
  configured: boolean;
  /** settings: nhập ở /ops; env: biến môi trường BILLING_*; null: chưa cấu hình. */
  source: "settings" | "env" | null;
  bank_bin: string;
  bank_name: string;
  account_no: string;
  account_name: string;
  updated_at: string | null;
  env_configured: boolean;
}

/** Bản cho Operator (khớp `OpsPlanRequestOut`). */
export interface OpsPlanRequest extends PlanRequest {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  tenant_plan: ApiPlanId;
  requested_by_email: string | null;
}

export interface RepoStats {
  /** Khóa cũ, chỉ đếm file Python; dùng files_by_language nếu có. */
  python_files: number;
  /** Số file theo ngôn ngữ, ví dụ { python: 58, java: 149 } (pipeline_version >= 4). */
  files_by_language?: Partial<Record<string, number>>;
  /** Số bài test nhận diện được (pytest/unittest, JUnit/TestNG). */
  tests?: number;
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
  /** Commit mà đồ thị hiện có được dựng từ đó; null nếu thư mục không phải repo git. */
  commit_sha: string | null;
  /** Ai trong workspace thấy repo: mọi thành viên, chỉ người được cấp, hoặc theo GitHub. */
  access_mode?: "tenant" | "manual" | "github";
  pipeline_version: string | null;
  /** Tóm tắt thay đổi so với lần quét trước (backend worker/scan_changes.py). */
  changes_summary?: ScanChangesSummary | null;
  /** Repo đọc qua GitHub App (có thể private); null với repo công khai hoặc thư mục. */
  github_repo_id?: number | null;
  /** URL GitHub của repo; null với thư mục cục bộ. */
  source_url?: string | null;
  created_at: string;
}

/** Một lần cài GitHub App gắn với workspace (khớp `GitHubInstallationOut`). */
export interface GitHubInstallation {
  installation_id: number;
  account_login: string;
  account_type: string;
  suspended_at: string | null;
  created_at: string;
}

/** GET /github/status (khớp `GitHubStatusOut`). */
export interface GitHubStatus {
  /** Máy chủ đã cấu hình GitHub App. */
  app_enabled: boolean;
  connected: boolean;
  /** Phải kết nối GitHub trước khi thêm repo. */
  connect_required: boolean;
  /** Owner/admin: được kết nối và gỡ kết nối. */
  can_manage: boolean;
  /** Được thêm repo bằng thư mục trên máy chạy backend (chỉ khi chạy cục bộ). */
  local_scan?: boolean;
  installations: GitHubInstallation[];
}

/** Repo App được đọc (khớp `GitHubRepoOut`). */
export interface GitHubRepo {
  id: number;
  owner: string;
  name: string;
  full_name: string;
  private: boolean;
  default_branch: string | null;
  url: string;
  /** Repo đã thêm vào workspace (id repo của workspace). */
  added_repo_id: string | null;
}

/** GET /github/repos (khớp `GitHubReposOut`). */
export interface GitHubRepos {
  repos: GitHubRepo[];
  truncated: boolean;
  /** Login các tài khoản mà App đã bị gỡ hoặc tạm ngưng. */
  unavailable: string[];
}

export type ScanChangeKind = "added" | "modified" | "removed";

/** `repos.changes_summary`: lần quét gần nhất so với lần trước. */
export interface ScanChangesSummary {
  /** true: lần quét đầu tiên, chưa có gì để so. */
  baseline: boolean;
  from_commit: string | null;
  to_commit: string | null;
  from_pipeline: string | null;
  to_pipeline: string | null;
  /** false: lần trước chưa có hash thân node nên chưa biết node nào đã sửa. */
  modified_known: boolean;
  counts: Record<ScanChangeKind, number>;
}

/** GET /repos/{id}/updates (khớp `RepoUpdatesOut`). */
export interface RepoUpdates {
  source: "github" | "local";
  current_commit: string | null;
  latest_commit: string | null;
  /** null: không biết (thư mục không phải repo git, GitHub lỗi hoặc giới hạn tốc độ). */
  has_update: boolean | null;
  checked_at: string;
  error: string | null;
}

export interface ScanChange {
  node_id: string;
  change: ScanChangeKind;
  kind: NodeKind;
  name: string;
  path: string;
  line: number | null;
}

/** GET /repos/{id}/scan-changes (khớp `ScanUpdatesOut`). */
export interface ScanUpdates {
  summary: ScanChangesSummary | null;
  items: ScanChange[];
  total: number;
  limitations: string[];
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
  /** Bài test theo quy ước pytest mặc định (hàm test* hoặc method test* của class Test*). */
  is_test: boolean;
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
  /** Số bài test trong toàn bộ vùng ảnh hưởng (trước khi cắt theo limit). */
  affected_tests_total: number;
  /** Số node điểm vào theo tên decorator, ví dụ {"router.get": 3, "mcp.tool": 1}. */
  affected_entries: Record<string, number>;
}

export interface FileNeighbor {
  file: NodeInfo;
  /** Có cạnh IMPORTS theo chiều của danh sách chứa dòng này. */
  imports: boolean;
  edge_count: number;
  call_site_count: number;
  via_mcp: boolean;
}

export interface FileNeighbors {
  file: NodeInfo;
  min_confidence: Confidence;
  /** File này phụ thuộc vào. */
  outgoing: FileNeighbor[];
  /** Phụ thuộc vào file này. */
  incoming: FileNeighbor[];
}

export interface TestsFor {
  root: NodeInfo;
  depth: number;
  min_confidence: Confidence;
  total: number;
  tests: { node: NodeInfo; distance: number; confidence: Confidence }[];
  truncated: boolean;
  /** Giới hạn của cách nhận diện test, hiển thị cho người dùng. */
  limitations: string[];
}

export interface Architecture {
  node_counts: Partial<Record<NodeKind, number>>;
  edge_counts: Partial<Record<EdgeKind, number>>;
  tests_total: number;
  /** Số hàm điểm vào theo tên decorator. */
  entries: Record<string, number>;
  hotspots: { node: NodeInfo; fan_in: number; fan_out: number }[];
  /** Mỗi vòng là các file import lẫn nhau. */
  import_cycles: string[][];
  import_cycles_total: number;
  min_confidence: Confidence;
}

export interface DeadCode {
  total: number;
  /** Ứng viên để xem lại, không phải kết luận: xem `limitations`. */
  candidates: NodeInfo[];
  truncated: boolean;
  limitations: string[];
}

export interface ChangesRequest {
  /** `lines` là các khoảng [đầu, cuối]; bỏ trống nghĩa là cả file. */
  files: { path: string; lines?: [number, number][] }[];
  depth?: number;
  min_confidence?: Confidence;
  limit?: number;
  /** Như follow_overrides của /impact; backend mặc định true. */
  follow_overrides?: boolean;
}

export interface Changes {
  depth: number;
  min_confidence: Confidence;
  changed: NodeInfo[];
  unknown_files: string[];
  affected_total: number;
  affected: { node: NodeInfo; distance: number }[];
  affected_tests_total: number;
  affected_tests: { node: NodeInfo; distance: number }[];
  changed_tests: NodeInfo[];
  affected_entries: Record<string, number>;
  truncated: boolean;
}

export interface Trace {
  source: NodeInfo;
  target: NodeInfo;
  depth: number;
  min_confidence: Confidence;
  /** null: không có đường gọi trong `depth` bước. */
  distance: number | null;
  paths: string[][];
  nodes: NodeInfo[];
  edges: EdgeInfo[];
  truncated: boolean;
}

export interface Code {
  path: string;
  start_line: number;
  end_line: number;
  text: string;
  truncated: boolean;
}

/** GET /repos/{id}/commits (khớp `CommitsOut`). */
export interface CommitInfo {
  sha: string;
  title: string;
  author: string | null;
  committed_at: string | null;
}

export interface CommitList {
  ref: string | null;
  commits: CommitInfo[];
}

export type CompareChangeKind = "added" | "modified" | "removed";

export interface CompareChangedNode {
  node_id: string;
  change: CompareChangeKind;
  kind: string;
  name: string;
  path: string;
  line: number | null;
}

export interface CompareImpactedNode {
  node_id: string;
  kind: string;
  name: string;
  path: string;
  line: number | null;
  distance: number;
  is_test: boolean;
}

/** GET /repos/{id}/compare (khớp `CompareOut`): chỉ có id, tên, đường dẫn, số dòng. */
export interface CommitCompare {
  base: string;
  head: string;
  counts: Record<string, number>;
  truncated: boolean;
  changed_truncated?: boolean;
  depth: number;
  changed: CompareChangedNode[];
  impacted: CompareImpactedNode[];
  limitations: string[];
  cached: boolean;
}
