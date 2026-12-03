import {
  type CSSProperties,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { useThemeStore } from "../../features/auth/themeStore";
import { THEMES, type ThemeDef, quickThemes } from "../../features/auth/themes";
import "../../styles/theme-menu.css";

/**
 * Nút chọn giao diện ở thanh trên (thay nút Sáng/Tối). Bấm thì các giao diện xoè ra quanh nút
 * như cánh bông tuyết; rê chuột hoặc dùng phím mũi tên lên một ô để xem thử, bấm để chọn. Ô cuối
 * ("···") mở danh sách đầy đủ. Mọi nơi có nút giao diện dùng chung component này.
 *
 * - Xem thử chỉ đổi thuộc tính trên <html> (previewTheme), không lưu; đóng menu mà chưa chọn
 *   thì khôi phục giao diện cũ. Chỉ xem thử bằng chuột và bàn phím, cảm ứng thì bấm là chọn.
 * - Hướng xoè được chọn để mọi ô nằm trong màn hình (nút thường sát góc phải trên).
 */

const RADIUS = 86;
const ITEM_R = 18;
const SPAN_DEG = 160;
const EDGE = 8;
const PREVIEW_DELAY_MS = 150;

interface Slot {
  x: number;
  y: number;
}

/** Chọn góc xoè: hợp lệ là mọi ô cách mép ≥ EDGE; trong các góc hợp lệ lấy góc gần hướng tâm màn hình nhất. */
function fanSlots(cx: number, cy: number, n: number): Slot[] {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const step = n > 1 ? SPAN_DEG / (n - 1) : 0;
  const toCenter = Math.atan2(vh / 2 - cy, vw / 2 - cx);
  const layout = (centerDeg: number) =>
    Array.from({ length: n }, (_, i) => {
      const a = ((centerDeg - SPAN_DEG / 2 + i * step) * Math.PI) / 180;
      return { x: RADIUS * Math.cos(a), y: RADIUS * Math.sin(a) };
    });
  const clearance = (slots: Slot[]) =>
    Math.min(
      ...slots.map((s) => {
        const x = cx + s.x;
        const y = cy + s.y;
        return Math.min(x - ITEM_R, vw - x - ITEM_R, y - ITEM_R, vh - y - ITEM_R);
      }),
    );
  let best: { slots: Slot[]; score: number; diff: number } | null = null;
  for (let c = 0; c < 360; c += 10) {
    const slots = layout(c);
    const score = clearance(slots);
    const rad = (c * Math.PI) / 180;
    let diff = Math.abs(rad - toCenter) % (2 * Math.PI);
    if (diff > Math.PI) diff = 2 * Math.PI - diff;
    const valid = score >= EDGE;
    const bestValid = best !== null && best.score >= EDGE;
    if (
      best === null ||
      (valid && (!bestValid || diff < best.diff)) ||
      (!valid && !bestValid && score > best.score)
    ) {
      best = { slots, score, diff };
    }
  }
  return best ? best.slots : layout(90);
}

/** Chấm hai màu (nền + màu nhấn) của một giao diện, đọc từ biến màu thật của giao diện đó. */
export function ThemeDot({
  base,
  palette,
  size = 20,
}: {
  base: string;
  palette: string | null;
  size?: number;
}) {
  return (
    <span
      className="ce-tm-dot"
      data-theme={base}
      data-palette={palette ?? undefined}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <i />
    </span>
  );
}

interface Props {
  /** Class của nút (đồng bộ kiểu với từng thanh trên: site-theme-btn, ce-console-iconbtn...). */
  className: string;
  /** Kích thước chấm trên nút. */
  size?: number;
  tabIndex?: number;
  "aria-hidden"?: boolean | "true" | "false";
}

export function ThemeMenu({ className, size = 18, tabIndex, "aria-hidden": ariaHidden }: Props) {
  const theme = useThemeStore((s) => s.theme);
  const resolvedTheme = useThemeStore((s) => s.resolvedTheme);
  const palette = useThemeStore((s) => s.palette);
  const setTheme = useThemeStore((s) => s.setTheme);
  const previewTheme = useThemeStore((s) => s.previewTheme);

  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"fan" | "all">("fan");
  const [slots, setSlots] = useState<Slot[]>([]);
  const [anchor, setAnchor] = useState({ cx: 0, cy: 0, right: 0, bottom: 0 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const timer = useRef<number | null>(null);

  const quick = quickThemes(theme);
  const slotCount = quick.length + 1; // + ô "···"

  const clearTimer = () => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  };

  const close = useCallback(
    (restoreFocus: boolean) => {
      clearTimer();
      previewTheme(null);
      setOpen(false);
      setMode("fan");
      if (restoreFocus) triggerRef.current?.focus();
    },
    [previewTheme],
  );

  const choose = (def: ThemeDef) => {
    clearTimer();
    setTheme(def.id);
    setOpen(false);
    setMode("fan");
    triggerRef.current?.focus();
  };

  const schedulePreview = (def: ThemeDef | null) => {
    clearTimer();
    timer.current = window.setTimeout(() => previewTheme(def ? def.id : null), PREVIEW_DELAY_MS);
  };

  // Tính vị trí các ô khi mở (và khi đổi sang danh sách đầy đủ thì chỉ cần neo của nút).
  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const r = triggerRef.current.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    setAnchor({ cx, cy, right: window.innerWidth - r.right, bottom: r.bottom });
    setSlots(fanSlots(cx, cy, slotCount));
  }, [open, slotCount]);

  // Đóng khi bấm ra ngoài, cuộn hoặc đổi cỡ cửa sổ.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (rootRef.current?.contains(t) || triggerRef.current?.contains(t)) return;
      close(false);
    };
    const onAway = () => close(false);
    document.addEventListener("pointerdown", onDown);
    window.addEventListener("resize", onAway);
    window.addEventListener("scroll", onAway, true);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      window.removeEventListener("resize", onAway);
      window.removeEventListener("scroll", onAway, true);
    };
  }, [open, close]);

  // Mở: đưa focus vào ô giao diện đang dùng.
  useEffect(() => {
    if (!open) return;
    const items = rootRef.current?.querySelectorAll<HTMLElement>("[role^='menuitem']");
    if (!items || items.length === 0) return;
    const checked = rootRef.current?.querySelector<HTMLElement>("[aria-checked='true']");
    (checked ?? items[0]).focus({ preventScroll: true });
  }, [open, mode]);

  useEffect(() => () => clearTimer(), []);

  const onMenuKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close(true);
      return;
    }
    if (e.key === "Tab") {
      close(false);
      return;
    }
    const items = Array.from(
      rootRef.current?.querySelectorAll<HTMLElement>("[role^='menuitem']") ?? [],
    );
    const i = items.indexOf(document.activeElement as HTMLElement);
    let next = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % items.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i - 1 + items.length) % items.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = items.length - 1;
    if (next >= 0) {
      e.preventDefault();
      items[next].focus();
    }
  };

  const current = THEMES.find((t) => t.id === theme);
  const label = `Giao diện: ${theme === "system" ? "Theo hệ thống" : (current?.label ?? "Tối")}. Bấm để đổi.`;

  const itemProps = (def: ThemeDef) => ({
    role: "menuitemradio" as const,
    "aria-checked": theme === def.id,
    "aria-label": def.label,
    onClick: () => choose(def),
    onPointerEnter: (e: React.PointerEvent) => {
      if (e.pointerType === "mouse") schedulePreview(def);
    },
    onPointerLeave: (e: React.PointerEvent) => {
      if (e.pointerType === "mouse") schedulePreview(null);
    },
    onFocus: () => schedulePreview(def),
  });

  const popup =
    open && typeof document !== "undefined"
      ? createPortal(
          <div ref={rootRef} role="menu" aria-label="Chọn giao diện" onKeyDown={onMenuKey}>
            {mode === "fan" ? (
              <div className="ce-tm-fan" style={{ left: anchor.cx, top: anchor.cy }}>
                <svg className="ce-tm-arms" width="1" height="1" overflow="visible" aria-hidden="true">
                  {slots.map((s, i) => (
                    <line
                      key={i}
                      x1="0"
                      y1="0"
                      x2={s.x}
                      y2={s.y}
                      style={{ "--i": i } as CSSProperties}
                    />
                  ))}
                </svg>
                {quick.map((def, i) => {
                  const s = slots[i];
                  if (!s) return null;
                  return (
                    <button
                      key={def.id}
                      type="button"
                      className="ce-tm-item"
                      style={{ "--dx": `${s.x}px`, "--dy": `${s.y}px`, "--i": i } as CSSProperties}
                      {...itemProps(def)}
                    >
                      <ThemeDot base={def.base} palette={def.palette} size={30} />
                      <span className="ce-tm-label">{def.label}</span>
                    </button>
                  );
                })}
                {slots[quick.length] ? (
                  <button
                    type="button"
                    role="menuitem"
                    aria-label="Tất cả giao diện"
                    className="ce-tm-item ce-tm-item--more"
                    style={
                      {
                        "--dx": `${slots[quick.length].x}px`,
                        "--dy": `${slots[quick.length].y}px`,
                        "--i": quick.length,
                      } as CSSProperties
                    }
                    onClick={() => {
                      clearTimer();
                      previewTheme(null);
                      setMode("all");
                    }}
                  >
                    <span className="ce-tm-more" aria-hidden="true">
                      ···
                    </span>
                    <span className="ce-tm-label">Tất cả</span>
                  </button>
                ) : null}
              </div>
            ) : (
              <div className="ce-tm-all" style={{ top: anchor.bottom + 8, right: anchor.right }}>
                {THEMES.map((def) => (
                  <button
                    key={def.id}
                    type="button"
                    className="ce-tm-row"
                    {...itemProps(def)}
                  >
                    <ThemeDot base={def.base} palette={def.palette} size={22} />
                    <span>{def.label}</span>
                  </button>
                ))}
              </div>
            )}
          </div>,
          document.body,
        )
      : null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={className}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title={label}
        aria-hidden={ariaHidden}
        tabIndex={tabIndex}
        onClick={() => (open ? close(false) : setOpen(true))}
      >
        <ThemeDot base={resolvedTheme} palette={palette} size={size} />
      </button>
      {popup}
    </>
  );
}
