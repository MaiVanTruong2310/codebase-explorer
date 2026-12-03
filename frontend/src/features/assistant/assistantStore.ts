import { create } from "zustand";
import { ApiError } from "../../api/client";
import type { MascotState } from "../mascot/Mascot";
import { MAX_TURN_CHARS, MAX_TURNS, assistantApi } from "./assistantApi";

/**
 * Trạng thái khung chat tư vấn. Chỉ nằm trong bộ nhớ: tải lại trang là mất hội thoại, và không
 * ghi vào localStorage hay gửi đi đâu ngoài các lần hỏi. Store dùng chung nên mở khung chat rồi
 * chuyển trang trong SPA vẫn giữ nguyên cuộc trò chuyện.
 */

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  /** Chỉ có ở tin của trợ lý: AI trả lời hay lấy từ tài liệu theo từ khoá. */
  source?: "ai" | "faq";
}

/** Câu hỏi gợi ý lúc mới mở; phải trả lời được bởi bộ FAQ (backend `STARTER_QUESTIONS`). */
export const STARTER_QUESTIONS = [
  "Các gói giá thế nào?",
  "Gói miễn phí giới hạn gì?",
  "Hỗ trợ những ngôn ngữ nào?",
  "Có lưu mã nguồn của tôi không?",
];

interface AssistantState {
  open: boolean;
  messages: ChatMessage[];
  suggestions: string[];
  pending: boolean;
  error: string | null;
  /** Tâm trạng của cáo (hàng hoạt hình trong sprite). */
  mood: MascotState;
  setOpen: (open: boolean) => void;
  send: (text: string) => Promise<void>;
  /** Đổi tâm trạng; có `backToIdleMs` thì tự về `idle` sau chừng đó. */
  setMood: (mood: MascotState, backToIdleMs?: number) => void;
}

let nextId = 1;
let moodTimer: number | undefined;

function friendlyError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return "Bạn hỏi hơi nhanh, thử lại sau ít phút nhé.";
    if (error.status === 404) return "Trợ lý đang tạm nghỉ. Bạn gửi câu hỏi ở trang Liên hệ nhé.";
  }
  return "Mình đang gặp sự cố, bạn thử lại sau hoặc gửi câu hỏi ở trang Liên hệ nhé.";
}

export const useAssistant = create<AssistantState>((set, get) => ({
  open: false,
  messages: [],
  suggestions: STARTER_QUESTIONS,
  pending: false,
  error: null,
  mood: "idle",

  setMood: (mood, backToIdleMs) => {
    window.clearTimeout(moodTimer);
    set({ mood });
    if (backToIdleMs !== undefined) {
      moodTimer = window.setTimeout(() => set({ mood: "idle" }), backToIdleMs);
    }
  },

  setOpen: (open) => {
    set({ open });
    // Mở khung chat thì cáo vẫy chào (không ghi đè lúc đang suy nghĩ).
    if (open && !get().pending && get().messages.length === 0) get().setMood("wave", 1800);
  },

  send: async (raw) => {
    const text = raw.trim().slice(0, MAX_TURN_CHARS);
    if (!text || get().pending) return;
    set((s) => ({
      messages: [...s.messages, { id: nextId++, role: "user", content: text }],
      suggestions: [],
      pending: true,
      error: null,
    }));
    get().setMood("thinking");
    try {
      // Tin của trợ lý có thể dài hơn giới hạn của một lượt; cắt khi gửi lại làm ngữ cảnh.
      const turns = get()
        .messages.slice(-MAX_TURNS)
        .map(({ role, content }) => ({ role, content: content.slice(0, MAX_TURN_CHARS) }));
      const reply = await assistantApi.chat(turns);
      set((s) => ({
        messages: [
          ...s.messages,
          { id: nextId++, role: "assistant", content: reply.reply, source: reply.source },
        ],
        suggestions: reply.suggestions,
        pending: false,
      }));
      // Cáo "nói" lâu hơn với câu dài, tối đa 4 giây.
      get().setMood("talking", Math.min(4000, 1200 + reply.reply.length * 15));
    } catch (error) {
      set({ pending: false, error: friendlyError(error) });
      get().setMood("oops", 3200);
    }
  },
}));
