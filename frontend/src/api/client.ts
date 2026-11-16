import type { Code, Confidence, Graph, Impact, Me, NodeInfo, Repo } from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | undefined>;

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
    try {
      const body: unknown = await res.json();
      const d = (body as { detail?: unknown }).detail;
      if (typeof d === "string") detail = d;
      else if (Array.isArray(d)) detail = d.map((x: { msg?: string }) => x.msg ?? "").join("; ");
    } catch {
      // body không phải JSON: giữ statusText
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export interface GraphOptions {
  depth: number;
  minConfidence: Confidence;
  imports: boolean;
}

export interface ImpactOptions {
  depth: number;
  minConfidence: Confidence;
  limit?: number;
}

export const api = {
  me: () => request<Me>("/me"),
  repos: () => request<Repo[]>("/repos"),
  repo: (repoId: string) => request<Repo>(`/repos/${repoId}`),
  addRepo: (path: string, name?: string) =>
    request<Repo>("/repos", { method: "POST", body: JSON.stringify({ path, name: name || undefined }) }),
  rescan: (repoId: string) => request<Repo>(`/repos/${repoId}/scan`, { method: "POST" }),
  tree: (repoId: string, parent: string) =>
    request<NodeInfo[]>(`/repos/${repoId}/tree?${query({ parent })}`),
  search: (repoId: string, q: string, limit = 20) =>
    request<NodeInfo[]>(`/repos/${repoId}/search?${query({ q, limit })}`),
  node: (repoId: string, node: string) =>
    request<NodeInfo>(`/repos/${repoId}/node?${query({ node })}`),
  graph: (repoId: string, node: string, o: GraphOptions) =>
    request<Graph>(
      `/repos/${repoId}/graph?${query({ node, depth: o.depth, min_confidence: o.minConfidence, imports: o.imports })}`,
    ),
  impact: (repoId: string, node: string, o: ImpactOptions) =>
    request<Impact>(
      `/repos/${repoId}/impact?${query({ node, depth: o.depth, min_confidence: o.minConfidence, limit: o.limit })}`,
    ),
  code: (repoId: string, node: string) => request<Code>(`/repos/${repoId}/code?${query({ node })}`),
};
