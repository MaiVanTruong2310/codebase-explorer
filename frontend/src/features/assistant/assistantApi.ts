import { ApiError } from "../../api/client";

/**
 * Gọi API trợ lý tư vấn (backend `api/routers/assistant.py`). Kiểu dữ liệu ở đây phải khớp
 * `ChatIn`, `ChatOut`, `StatusOut` của router đó. Công khai, không cần đăng nhập.
 */

export type AssistantRole = "user" | "assistant";

export interface AssistantTurn {
  role: AssistantRole;
  content: string;
}

export interface AssistantReply {
  reply: string;
  /** "ai": mô hình trả lời; "faq": lấy từ tài liệu theo từ khoá. */
  source: "ai" | "faq";
  suggestions: string[];
}

export interface AssistantStatus {
  available: boolean;
  mode: "ai" | "faq";
}

/** Phải khớp `service.MAX_TURN_CHARS` / `MAX_TURNS` ở backend, nếu không request bị 422. */
export const MAX_TURN_CHARS = 600;
export const MAX_TURNS = 12;

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api/assistant${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body: unknown = await res.json();
      const d = (body as { detail?: unknown }).detail;
      if (typeof d === "string") detail = d;
    } catch {
      // body không phải JSON: giữ statusText
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const assistantApi = {
  status: () => call<AssistantStatus>("/status"),
  chat: (turns: AssistantTurn[]) =>
    call<AssistantReply>("/chat", { method: "POST", body: JSON.stringify({ messages: turns }) }),
};
