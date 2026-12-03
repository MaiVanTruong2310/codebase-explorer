import { useQuery } from "@tanstack/react-query";
import {
  Fragment,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link, useRouter } from "../../app/router";
import { Mascot } from "../mascot/Mascot";
import { MAX_TURN_CHARS, assistantApi } from "./assistantApi";
import { STARTER_QUESTIONS, useAssistant } from "./assistantStore";
import "../../styles/assistant.css";

/**
 * Khung chat tư vấn của cáo tuyết, nổi ở góc phải dưới các trang công khai (trang chủ, bảng giá,
 * tài liệu, bảo mật...). Không hiện ở trang đăng nhập, hồ sơ hay console. Tự ẩn nếu backend tắt
 * trợ lý (`GET /api/assistant/status`). Backend: `api/routers/assistant.py`.
 */

const PUBLIC_PATHS = ["/", "/pricing", "/docs", "/security", "/changelog", "/contact", "/legal"];

function showsAssistant(pathname: string): boolean {
  return PUBLIC_PATHS.some((p) => pathname === p || (p !== "/" && pathname.startsWith(`${p}/`)));
}

/** Đường dẫn nội bộ trong câu trả lời (ví dụ /pricing) thành liên kết bấm được. */
const PATH_PATTERN = /(\/(?:pricing|docs|security|contact|register|changelog|legal)(?:\?[\w=&-]+)?)/g;

/** In đậm kiểu **chữ**: mô hình hay dùng; chỉ hỗ trợ đúng định dạng này, không phải markdown đầy đủ. */
const BOLD_PATTERN = /\*\*([^*\n]+)\*\*/g;

function linkify(text: string, onNavigate: () => void): ReactNode[] {
  // split với nhóm bắt: phần tử lẻ là đường dẫn khớp.
  return text
    .split(PATH_PATTERN)
    .map((part, i) =>
      i % 2 === 1 ? (
        <Link key={i} to={part} onClick={onNavigate}>
          {part}
        </Link>
      ) : (
        part
      ),
    );
}

function renderRich(text: string, onNavigate: () => void): ReactNode[] {
  // Cũng split với nhóm bắt: phần tử lẻ là chữ nằm trong cặp **.
  return text
    .split(BOLD_PATTERN)
    .map((chunk, i) =>
      i % 2 === 1 ? (
        <strong key={i}>{linkify(chunk, onNavigate)}</strong>
      ) : (
        <Fragment key={i}>{linkify(chunk, onNavigate)}</Fragment>
      ),
    );
}

const HINT_KEY = "ce.assistant.hint";

function hintSeen(): boolean {
  try {
    return window.sessionStorage.getItem(HINT_KEY) === "1";
  } catch {
    return false;
  }
}

function markHintSeen(): void {
  try {
    window.sessionStorage.setItem(HINT_KEY, "1");
  } catch {
    // trình duyệt chặn sessionStorage: chỉ mất việc nhớ đã hiện gợi ý
  }
}

export function AssistantWidget() {
  const { pathname } = useRouter();
  const allowed = showsAssistant(pathname);
  const { data: status } = useQuery({
    queryKey: ["assistant-status"],
    queryFn: assistantApi.status,
    enabled: allowed,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });
  if (!allowed || !status?.available) return null;
  return <AssistantPanel mode={status.mode} />;
}

function AssistantPanel({ mode }: { mode: "ai" | "faq" }) {
  const open = useAssistant((s) => s.open);
  const messages = useAssistant((s) => s.messages);
  const suggestions = useAssistant((s) => s.suggestions);
  const pending = useAssistant((s) => s.pending);
  const error = useAssistant((s) => s.error);
  const mood = useAssistant((s) => s.mood);
  const setOpen = useAssistant((s) => s.setOpen);
  const send = useAssistant((s) => s.send);

  const [draft, setDraft] = useState("");
  const [hint, setHint] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const wasOpen = useRef(false);

  // Gợi ý nổi sau vài giây ở lần ghé đầu tiên, chỉ khi khung chat chưa từng mở.
  useEffect(() => {
    if (open || hintSeen()) return undefined;
    const timer = window.setTimeout(() => {
      setHint(true);
      useAssistant.getState().setMood("wave", 1800);
    }, 5000);
    return () => window.clearTimeout(timer);
  }, [open]);

  // Tin mới thì cuộn xuống cuối.
  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [messages.length, pending, error, open]);

  // Mở thì đưa con trỏ vào ô nhập; đóng thì trả về nút mở.
  useEffect(() => {
    if (open) inputRef.current?.focus();
    else if (wasOpen.current) document.querySelector<HTMLButtonElement>(".assistant-launcher")?.focus();
    wasOpen.current = open;
  }, [open]);

  function openPanel() {
    markHintSeen();
    setHint(false);
    setOpen(true);
  }

  function dismissHint() {
    markHintSeen();
    setHint(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    void send(text);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") setOpen(false);
  }

  const closePanel = () => setOpen(false);

  if (!open) {
    return (
      <div className="assistant">
        <div className="assistant-dock">
          {hint ? (
            <div className="assistant-hint" role="status">
              <button type="button" className="assistant-hint-text" onClick={openPanel}>
                Cần tư vấn gói giá? Hỏi mình nhé!
              </button>
              <button
                type="button"
                className="assistant-hint-close"
                aria-label="Ẩn gợi ý"
                onClick={dismissHint}
              >
                ×
              </button>
            </div>
          ) : null}
          <Mascot
            state={mood}
            height={104}
            label="Mở khung chat với cáo tuyết, trợ lý tư vấn"
            className="assistant-launcher"
            onClick={openPanel}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="assistant">
      <section
        className="assistant-panel"
        role="dialog"
        aria-labelledby="assistant-title"
        onKeyDown={onKeyDown}
      >
        <header className="assistant-head">
          <Mascot state={mood} height={64} label="Cáo tuyết" />
          <div className="assistant-head-text">
            <h2 id="assistant-title">Cáo tuyết</h2>
            <p>Trợ lý tư vấn Codebase Explorer</p>
          </div>
          <button type="button" className="assistant-close" aria-label="Đóng khung chat" onClick={closePanel}>
            ×
          </button>
        </header>

        <div className="assistant-log" role="log" aria-live="polite" ref={logRef}>
          <div className="assistant-msg assistant-msg--bot">
            Chào bạn! Mình là cáo tuyết, trợ lý của Codebase Explorer. Mình trả lời về gói giá, ngôn ngữ
            hỗ trợ và cách bảo vệ dữ liệu. Bạn muốn hỏi gì?
          </div>
          {messages.map((m) => (
            <div key={m.id} className={`assistant-msg assistant-msg--${m.role === "user" ? "user" : "bot"}`}>
              {m.role === "assistant" ? renderRich(m.content, closePanel) : m.content}
              {m.role === "assistant" && m.source === "faq" && mode === "ai" ? (
                <span className="assistant-meta">Trả lời nhanh từ tài liệu</span>
              ) : null}
            </div>
          ))}
          {pending ? (
            <div className="assistant-msg assistant-msg--bot assistant-typing" aria-label="Đang trả lời">
              <span />
              <span />
              <span />
            </div>
          ) : null}
          {error ? (
            <div className="assistant-error" role="alert">
              {error}
            </div>
          ) : null}
        </div>

        {!pending && suggestions.length > 0 ? (
          <div className="assistant-chips">
            {(messages.length === 0 ? STARTER_QUESTIONS : suggestions).map((q) => (
              <button key={q} type="button" onClick={() => void send(q)}>
                {q}
              </button>
            ))}
          </div>
        ) : null}

        <form className="assistant-form" onSubmit={submit}>
          <input
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            maxLength={MAX_TURN_CHARS}
            placeholder="Hỏi về gói giá, ngôn ngữ, bảo mật…"
            aria-label="Câu hỏi của bạn"
            autoComplete="off"
          />
          <button type="submit" disabled={pending || !draft.trim()}>
            Gửi
          </button>
        </form>

        <p className="assistant-note">
          {mode === "ai"
            ? "Trợ lý AI có thể nhầm. Câu bạn gõ được gửi tới dịch vụ AI DeepSeek để tạo câu trả lời, nên đừng gửi mã nguồn, mật khẩu hay khóa API. "
            : "Đang trả lời từ tài liệu có sẵn, chưa dùng AI. "}
          Cần người thật?{" "}
          <Link to="/contact" onClick={closePanel}>
            Liên hệ đội ngũ
          </Link>
        </p>
      </section>
    </div>
  );
}
