import { create } from "zustand";
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  CheckCircleIcon,
  CloseIcon,
  InfoIcon,
} from "./Icons";

export type ToastTone = "success" | "error" | "info" | "warn";

export interface ToastItem {
  id: string;
  tone: ToastTone;
  title: string;
  description?: string;
  durationMs?: number;
}

interface ToastState {
  toasts: ToastItem[];
  push: (item: Omit<ToastItem, "id">) => string;
  dismiss: (id: string) => void;
  clear: () => void;
}

const timers = new Map<string, number>();

/** Kho trạng thái thông báo nổi (Toast) toàn cục. */
export const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  push: (item) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const duration = item.durationMs ?? 4000;
    const nextToast: ToastItem = { ...item, id };

    set((state) => ({
      toasts: [...state.toasts.slice(-4), nextToast],
    }));

    if (typeof window !== "undefined" && duration > 0) {
      const handle = window.setTimeout(() => {
        timers.delete(id);
        set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
      }, duration);
      timers.set(id, handle);
    }

    return id;
  },
  dismiss: (id) => {
    const handle = timers.get(id);
    if (handle !== undefined && typeof window !== "undefined") {
      window.clearTimeout(handle);
      timers.delete(id);
    }
    set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
  },
  clear: () => {
    if (typeof window !== "undefined") {
      timers.forEach((handle) => window.clearTimeout(handle));
    }
    timers.clear();
    set({ toasts: [] });
  },
}));

/** Hàm tiện ích bắn nhanh thông báo theo ngữ cảnh. */
export const toast = {
  success: (title: string, description?: string) =>
    useToastStore.getState().push({ tone: "success", title, description }),
  error: (title: string, description?: string) =>
    useToastStore.getState().push({ tone: "error", title, description }),
  info: (title: string, description?: string) =>
    useToastStore.getState().push({ tone: "info", title, description }),
  warn: (title: string, description?: string) =>
    useToastStore.getState().push({ tone: "warn", title, description }),
};

function ToastToneIcon({ tone }: { tone: ToastTone }) {
  if (tone === "success") return <CheckCircleIcon size={18} />;
  if (tone === "error") return <AlertCircleIcon size={18} />;
  if (tone === "warn") return <AlertTriangleIcon size={18} />;
  return <InfoIcon size={18} />;
}

/** Vùng hiển thị danh sách thông báo góc dưới bên phải. */
export function ToastViewport() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);

  return (
    <div
      className="ce-toast-viewport"
      role="region"
      aria-label="Thông báo hệ thống"
      aria-live="polite"
    >
      {toasts.map((item) => (
        <div key={item.id} className={`ce-toast ce-toast--${item.tone}`}>
          <span className="ce-toast-icon" aria-hidden="true">
            <ToastToneIcon tone={item.tone} />
          </span>
          <div className="ce-toast-body">
            <p className="ce-toast-title">{item.title}</p>
            {item.description ? <p className="ce-toast-desc">{item.description}</p> : null}
          </div>
          <button
            type="button"
            className="ce-toast-close"
            aria-label="Đóng thông báo"
            onClick={() => dismiss(item.id)}
          >
            <CloseIcon size={15} />
          </button>
        </div>
      ))}
    </div>
  );
}
