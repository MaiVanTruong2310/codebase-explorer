import type {
  ApiPlanId,
  Architecture,
  BillingCycleId,
  Changes,
  ChangesRequest,
  Code,
  Confidence,
  DeadCode,
  FileNeighbors,
  GitHubRepos,
  GitHubStatus,
  Graph,
  Impact,
  Me,
  NodeInfo,
  BillingStatus,
  PlanRequest,
  Repo,
  RepoUpdates,
  CommitCompare,
  CommitList,
  ScanUpdates,
  TenantPlan,
  TestsFor,
  Trace,
} from "./types";
import { redirectIfMaintenance } from "../features/maintenance/maintenance";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    /** Mã lỗi máy đọc được, ví dụ "plan_limit" khi gói của workspace không cho phép. */
    public readonly code?: string,
  ) {
    super(message);
  }
}

/** Lỗi do gói của workspace chặn (403 plan_limit): nên gợi ý nâng cấp gói. */
export function isPlanLimitError(error: unknown): error is ApiError {
  return error instanceof ApiError && error.code === "plan_limit";
}

type Params = Record<string, string | number | boolean | undefined>;

/** Một đoạn đường dẫn: id lấy từ hash URL (người dùng, hoặc link do người khác gửi) không được
 *  chứa `/`, `..` hay `?` để đổi đích của request. */
function seg(value: string): string {
  return encodeURIComponent(value);
}

function query(params: Params): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  return search.toString();
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    let code: string | undefined;
    try {
      const body: unknown = await res.json();
      const d = (body as { detail?: unknown }).detail;
      if (typeof d === "string") detail = d;
      else if (Array.isArray(d)) detail = d.map((x: { msg?: string }) => x.msg ?? "").join("; ");
      const c = (body as { code?: unknown }).code;
      if (typeof c === "string") code = c;
    } catch {
      // body không phải JSON: giữ statusText
    }
    redirectIfMaintenance(res.status, code);
    throw new ApiError(res.status, detail, code);
  }
  if (res.status === 204) return undefined as T; // không có nội dung (DELETE)
  return (await res.json()) as T;
}

export interface GraphOptions {
  depth: number;
  minConfidence: Confidence;
  imports: boolean;
  inherits?: boolean;
  overrides?: boolean;
  references?: boolean;
}

export interface ImpactOptions {
  depth: number;
  minConfidence: Confidence;
  limit?: number;
  /** Đi qua cạnh OVERRIDES; backend mặc định true. */
  followOverrides?: boolean;
}

export interface TestsForOptions {
  depth?: number;
  minConfidence?: Confidence;
  limit?: number;
  followOverrides?: boolean;
}

export interface FileNeighborsOptions {
  minConfidence?: Confidence;
}

export interface TraceOptions {
  depth?: number;
  minConfidence?: Confidence;
  kPaths?: number;
  followOverrides?: boolean;
}

export interface ArchitectureOptions {
  minConfidence?: Confidence;
  limit?: number;
}

export interface DeadCodeOptions {
  limit?: number;
}

export const api = {
  me: () => request<Me>("/me"),
  tenantPlan: () => request<TenantPlan>("/tenant/plan"),
  /** Chỉ hạ gói; nâng gói trả 402 và phải đi qua createPlanRequest. */
  setTenantPlan: (plan: ApiPlanId) =>
    request<TenantPlan>("/tenant/plan", { method: "PUT", body: JSON.stringify({ plan }) }),
  /** Đã có tài khoản nhận tiền chưa; chưa thì không tạo được mã VietQR (owner). */
  billingStatus: () => request<BillingStatus>("/tenant/billing"),
  planRequests: () => request<PlanRequest[]>("/tenant/plan-requests"),
  /** Tạo yêu cầu nâng gói, nhận mã VietQR; gói chỉ đổi khi Operator duyệt. */
  createPlanRequest: (plan: ApiPlanId, cycle: BillingCycleId, seats: number) =>
    request<PlanRequest>("/tenant/plan-requests", {
      method: "POST",
      body: JSON.stringify({ plan, cycle, seats }),
    }),
  cancelPlanRequest: (id: string) =>
    request<PlanRequest>(`/tenant/plan-requests/${seg(id)}/cancel`, { method: "POST" }),
  repos: () => request<Repo[]>("/repos"),
  repo: (repoId: string) => request<Repo>(`/repos/${seg(repoId)}`),
  addRepo: (path: string, name?: string) =>
    request<Repo>("/repos", { method: "POST", body: JSON.stringify({ path, name: name || undefined }) }),
  /** Trạng thái kết nối GitHub App của workspace. */
  githubStatus: () => request<GitHubStatus>("/github/status"),
  /** Repo (kể cả private) mà GitHub App của workspace đọc được. Chỉ owner/admin. */
  githubRepos: () => request<GitHubRepos>("/github/repos"),
  /** Gỡ một installation khỏi workspace (không gỡ App trên GitHub). */
  disconnectGitHub: (installationId: number) =>
    request<void>(`/github/installations/${installationId}`, { method: "DELETE" }),
  /** Quét repo GitHub (POST /repos/github, khớp `RepoGitHubCreate`). Repo private cần đã
   * kết nối GitHub App; chưa kết nối thì lỗi 409 `github_not_connected`. */
  addGitHubRepo: (url: string, name?: string, ref?: string) =>
    request<Repo>("/repos/github", {
      method: "POST",
      body: JSON.stringify({ url, name: name || undefined, ref: ref || undefined }),
    }),
  rescan: (repoId: string) => request<Repo>(`/repos/${seg(repoId)}/scan`, { method: "POST" }),
  /** Xoá repo khỏi workspace cùng đồ thị và quyền xem (chỉ owner/admin). Mã nguồn không bị
   * đụng tới. */
  deleteRepo: (repoId: string) =>
    request<void>(`/repos/${seg(repoId)}`, { method: "DELETE" }),
  /** Nguồn có commit mới hơn đồ thị không (backend worker/upstream.py). */
  repoUpdates: (repoId: string) => request<RepoUpdates>(`/repos/${seg(repoId)}/updates`),
  /** Node thêm/sửa/xoá ở lần quét gần nhất so với lần trước. */
  scanChanges: (repoId: string, limit = 2000) =>
    request<ScanUpdates>(`/repos/${seg(repoId)}/scan-changes?${query({ limit })}`),
  /** Commit gần đây của nhánh (chỉ repo GitHub). */
  commits: (repoId: string, ref?: string, limit = 30) =>
    request<CommitList>(`/repos/${seg(repoId)}/commits?${query({ ref, limit })}`),
  /** Node đổi và nơi bị ảnh hưởng giữa hai commit (gói có impact). */
  compareCommits: (repoId: string, base: string, head: string, depth = 5) =>
    request<CommitCompare>(`/repos/${seg(repoId)}/compare?${query({ base, head, depth })}`),
  tree: (repoId: string, parent: string) =>
    request<NodeInfo[]>(`/repos/${seg(repoId)}/tree?${query({ parent })}`),
  search: (repoId: string, q: string, limit = 20) =>
    request<NodeInfo[]>(`/repos/${seg(repoId)}/search?${query({ q, limit })}`),
  node: (repoId: string, node: string) =>
    request<NodeInfo>(`/repos/${seg(repoId)}/node?${query({ node })}`),
  graph: (repoId: string, node: string, o: GraphOptions) =>
    request<Graph>(
      `/repos/${seg(repoId)}/graph?${query({
        node,
        depth: o.depth,
        min_confidence: o.minConfidence,
        imports: o.imports,
        inherits: o.inherits,
        overrides: o.overrides,
        references: o.references,
      })}`,
    ),
  impact: (repoId: string, node: string, o: ImpactOptions) =>
    request<Impact>(
      `/repos/${seg(repoId)}/impact?${query({ node, depth: o.depth, min_confidence: o.minConfidence, limit: o.limit, follow_overrides: o.followOverrides })}`,
    ),
  testsFor: (repoId: string, node: string, o: TestsForOptions = {}) =>
    request<TestsFor>(
      `/repos/${seg(repoId)}/tests-for?${query({ node, depth: o.depth, min_confidence: o.minConfidence, limit: o.limit, follow_overrides: o.followOverrides })}`,
    ),
  fileNeighbors: (repoId: string, node: string, o: FileNeighborsOptions = {}) =>
    request<FileNeighbors>(
      `/repos/${seg(repoId)}/file-neighbors?${query({ node, min_confidence: o.minConfidence })}`,
    ),
  trace: (repoId: string, source: string, target: string, o: TraceOptions = {}) =>
    request<Trace>(
      `/repos/${seg(repoId)}/trace?${query({ source, target, depth: o.depth, min_confidence: o.minConfidence, k_paths: o.kPaths, follow_overrides: o.followOverrides })}`,
    ),
  architecture: (repoId: string, o: ArchitectureOptions = {}) =>
    request<Architecture>(
      `/repos/${seg(repoId)}/architecture?${query({ min_confidence: o.minConfidence, limit: o.limit })}`,
    ),
  deadCode: (repoId: string, o: DeadCodeOptions = {}) =>
    request<DeadCode>(`/repos/${seg(repoId)}/dead-code?${query({ limit: o.limit })}`),
  changes: (repoId: string, body: ChangesRequest) =>
    request<Changes>(`/repos/${seg(repoId)}/changes`, { method: "POST", body: JSON.stringify(body) }),
  code: (repoId: string, node: string) => request<Code>(`/repos/${seg(repoId)}/code?${query({ node })}`),
};
