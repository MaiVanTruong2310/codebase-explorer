import { type PointerEvent, useCallback, useState } from "react";

function load(key: string, fallback: number): number {
  try {
    const v = Number(window.localStorage.getItem(key));
    return Number.isFinite(v) && v > 0 ? v : fallback;
  } catch {
    return fallback;
  }
}

function save(key: string, value: number): void {
  try {
    window.localStorage.setItem(key, String(Math.round(value)));
  } catch {
    // trình duyệt chặn lưu: chỉ mất kích thước đã chỉnh
  }
}

/** Độ rộng một cột, nhớ giữa các lần mở trong trình duyệt này. */
export function usePaneWidth(key: string, fallback: number, min: number, max: number) {
  const [width, setWidth] = useState(() => Math.min(max, Math.max(min, load(key, fallback))));
  const set = useCallback(
    (w: number) => {
      const clamped = Math.min(max, Math.max(min, w));
      setWidth(clamped);
      save(key, clamped);
    },
    [key, min, max],
  );
  return [width, set] as const;
}

/** Cột đang hiện hay ẩn, nhớ giữa các lần mở trong trình duyệt này. */
export function usePaneOpen(key: string) {
  const [open, setOpen] = useState(() => load(key, 1) !== 2);
  const set = useCallback(
    (value: boolean) => {
      setOpen(value);
      save(key, value ? 1 : 2);
    },
    [key],
  );
  return [open, set] as const;
}

/** Icon thanh bên: khung chữ nhật, vạch đậm ở bên trái hoặc bên phải. */
export function SidebarIcon({ side }: { side: "left" | "right" }) {
  const x = side === "left" ? 5.5 : 10.5;
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden>
      <rect x="1.5" y="2.5" width="13" height="11" rx="2" />
      <path d={`M${x} 2.5v11`} />
      <rect
        x={side === "left" ? 1.5 : x}
        y="2.5"
        width="4"
        height="11"
        rx="1"
        fill="currentColor"
        fillOpacity="0.2"
        stroke="none"
      />
    </svg>
  );
}

/** Dải hẹp thay cho cột đang ẩn: bấm để hiện lại. */
export function CollapsedRail({
  label,
  side,
  shortcut,
  onOpen,
}: {
  label: string;
  side: "left" | "right";
  shortcut: string;
  onOpen: () => void;
}) {
  return (
    <button
      className={`rail rail-${side}`}
      onClick={onOpen}
      title={`Hiện ${label.toLowerCase()} (${shortcut})`}
      aria-label={`Hiện ${label.toLowerCase()}`}
    >
      <SidebarIcon side={side} />
      <span className="rail-label">{label}</span>
    </button>
  );
}

/** Thanh kéo đổi độ rộng cột. `side="left"`: cột nằm bên trái thanh kéo. */
export function Resizer({
  width,
  onChange,
  side,
  label,
}: {
  width: number;
  onChange: (w: number) => void;
  side: "left" | "right";
  label: string;
}) {
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = width;
    const target = e.currentTarget;
    target.setPointerCapture(e.pointerId);
    document.body.classList.add("resizing");
    const move = (ev: globalThis.PointerEvent) => {
      const dx = ev.clientX - startX;
      onChange(side === "left" ? startW + dx : startW - dx);
    };
    const up = () => {
      document.body.classList.remove("resizing");
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", up);
    };
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", up);
  };
  return (
    <div
      className="resizer"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={Math.round(width)}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onKeyDown={(e) => {
        const step = e.shiftKey ? 40 : 10;
        if (e.key === "ArrowLeft") onChange(side === "left" ? width - step : width + step);
        if (e.key === "ArrowRight") onChange(side === "left" ? width + step : width - step);
      }}
    />
  );
}
