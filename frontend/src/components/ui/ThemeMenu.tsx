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
import { THEMES, type ThemeDef } from "../../features/auth/themes";
import "../../styles/theme-menu.css";

/**
 * Nút chọn giao diện ở thanh trên (thay nút Sáng/Tối). Bấm thì một bông tuyết 6 cánh nở ra từ
 * nút: các cánh vươn dài dần, rẽ nhánh chữ V, và mỗi giao diện nằm trên một cánh (vòng trong rồi
 * vòng ngoài). Rê chuột hoặc dùng phím mũi tên lên một ô để xem thử, bấm để chọn; tên giao diện
 * đang trỏ hiện ở tâm bông tuyết. Mọi nơi có nút giao diện dùng chung component này.
 *
 * - Xem thử chỉ đổi thuộc tính trên <html> (previewTheme), không lưu; đóng menu mà chưa chọn
 *   thì khôi phục giao diện cũ. Chỉ xem thử bằng chuột và bàn phím, cảm ứng thì bấm là chọn.
 * - Bông tuyết nằm giữa màn hình (thu nhỏ nếu màn nhỏ); hoạt ảnh nở ra từ chính nút.
 */

const ARMS = 6;
const RING0 = 84; // bán kính vòng trong
const RING_GAP = 72; // khoảng cách giữa các vòng
const NODE_R = 21; // bán kính ô giao diện
const HUB_R = 36; // cánh bắt đầu ngoài chữ ở tâm
const TWIG = 30; // chiều dài nhánh chữ V
const EDGE = 8;
const PREVIEW_DELAY_MS = 150;

interface FlakeNode {
  def: ThemeDef;
  x: number;
  y: number;
  ring: number;
}

const polar = (r: number, deg: number) => {
  const a = (deg * Math.PI) / 180;
  return { x: r * Math.cos(a), y: r * Math.sin(a) };
};
const armDeg = (arm: number) => -90 + (360 / ARMS) * arm;

/** Hình học cố định của bông tuyết: toạ độ tính từ tâm, cánh đầu tiên chỉ lên trên. */
function buildGeometry(themes: readonly ThemeDef[]) {
  const rings = Math.max(1, Math.ceil(themes.length / ARMS));
  const nodes: FlakeNode[] = themes.map((def, i) => {
    const ring = Math.floor(i / ARMS);
    const p = polar(RING0 + ring * RING_GAP, armDeg(i % ARMS));
    return { def, ring, ...p };
  });
  const outer = RING0 + (rings - 1) * RING_GAP;
  const arms = Array.from({ length: ARMS }, (_, k) => {
    const a = polar(HUB_R, armDeg(k));
    const b = polar(outer, armDeg(k));
    return `M${a.x.toFixed(1)} ${a.y.toFixed(1)}L${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
  });
  // Nhánh chữ V ở giữa mỗi khoảng giữa hai vòng, mở 60° so với cánh như tinh thể tuyết thật.
  const twigs: { d: string; ring: number }[] = [];
  for (let k = 0; k < ARMS; k++) {
    for (let j = 0; j < rings; j++) {
      const base = polar(RING0 + j * RING_GAP + RING_GAP / 2, armDeg(k));
      for (const side of [-60, 60]) {
        const e = polar(TWIG - j * 3, armDeg(k) + side);
        twigs.push({
          d: `M${base.x.toFixed(1)} ${base.y.toFixed(1)}l${e.x.toFixed(1)} ${e.y.toFixed(1)}`,
          ring: j,
        });
      }
    }
  }
  // Lục giác nối các ô cùng vòng.
  const hexes = Array.from({ length: rings }, (_, j) =>
    Array.from({ length: ARMS }, (_, k) => {
      const p = polar(RING0 + j * RING_GAP, armDeg(k));
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
    }).join(" "),
  );
  return { nodes, arms, twigs, hexes, radius: outer + NODE_R + 8 };
}

const GEO = buildGeometry(THEMES);

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), Math.max(lo, hi));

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
  /** Hiện chữ "Giao diện" cạnh chấm màu (ẩn khi màn hẹp). */
  showLabel?: boolean;
  tabIndex?: number;
  "aria-hidden"?: boolean | "true" | "false";
}

export function ThemeMenu({
  className,
  size = 18,
  showLabel = false,
  tabIndex,
  "aria-hidden": ariaHidden,
}: Props) {
  const theme = useThemeStore((s) => s.theme);
  const resolvedTheme = useThemeStore((s) => s.resolvedTheme);
  const palette = useThemeStore((s) => s.palette);
  const setTheme = useThemeStore((s) => s.setTheme);
  const previewTheme = useThemeStore((s) => s.previewTheme);

  const [open, setOpen] = useState(false);
  const [hot, setHot] = useState<string | null>(null);
  // Tâm bông tuyết (đã kéo vào màn hình) và độ lệch từ tâm tới nút để hoạt ảnh nở ra từ nút.
  const [place, setPlace] = useState({ x: 0, y: 0, fx: 0, fy: 0, s: 1 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const timer = useRef<number | null>(null);
  // Con trỏ đang nằm yên trên chỗ một ô vừa nảy ra (thường là ngay trên nút) không được tính là rê chuột.
  const armed = useRef(false);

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
      setHot(null);
      if (restoreFocus) triggerRef.current?.focus();
    },
    [previewTheme],
  );

  const choose = (def: ThemeDef) => {
    clearTimer();
    setTheme(def.id);
    setOpen(false);
    setHot(null);
    triggerRef.current?.focus();
  };

  const schedulePreview = (def: ThemeDef | null) => {
    clearTimer();
    timer.current = window.setTimeout(() => previewTheme(def ? def.id : null), PREVIEW_DELAY_MS);
  };

  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    armed.current = false;
    const t = window.setTimeout(() => {
      armed.current = true;
    }, 450);
    const r = triggerRef.current.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    // Bông tuyết luôn ở giữa màn hình; màn nhỏ thì thu nhỏ cho vừa.
    const x = window.innerWidth / 2;
    const y = window.innerHeight / 2;
    const s = Math.min(1, (Math.min(x, y) - EDGE) / GEO.radius);
    setPlace({ x, y, fx: (cx - x) / s, fy: (cy - y) / s, s });
    return () => window.clearTimeout(t);
  }, [open]);

  // Đóng khi bấm ra ngoài, cuộn hoặc đổi cỡ cửa sổ.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      const t = e.target as Element;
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
    const items = rootRef.current?.querySelectorAll<HTMLElement>("[role='menuitemradio']");
    if (!items || items.length === 0) return;
    const checked = rootRef.current?.querySelector<HTMLElement>("[aria-checked='true']");
    (checked ?? items[0]).focus({ preventScroll: true });
  }, [open]);

  // Gỡ menu (đổi trang) lúc đang xem thử: huỷ hẹn giờ và trả giao diện về theme đã lưu.
  useEffect(() => () => {
    clearTimer();
    previewTheme(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
      rootRef.current?.querySelectorAll<HTMLElement>("[role='menuitemradio']") ?? [],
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
  const currentLabel = theme === "system" ? "Theo hệ thống" : (current?.label ?? "Tối");
  const label = `Giao diện: ${currentLabel}. Bấm để đổi.`;

  const popup =
    open && typeof document !== "undefined"
      ? createPortal(
          <div ref={rootRef} role="menu" aria-label="Chọn giao diện" onKeyDown={onMenuKey}>
            <span className="ce-tm-veil" />
            <div
              className="ce-tm-flake"
              style={{ left: place.x, top: place.y, "--s": place.s } as CSSProperties}
            >
              <div
                className="ce-tm-bloom"
                style={{ "--fx": `${place.fx}px`, "--fy": `${place.fy}px` } as CSSProperties}
              >
                <span
                  className="ce-tm-halo"
                  style={{ width: GEO.radius * 2 + 24, height: GEO.radius * 2 + 24 }}
                />
                <svg
                  className="ce-tm-crystal"
                  width={GEO.radius * 2}
                  height={GEO.radius * 2}
                  viewBox={`${-GEO.radius} ${-GEO.radius} ${GEO.radius * 2} ${GEO.radius * 2}`}
                  aria-hidden="true"
                >
                  {GEO.hexes.map((pts, j) => (
                    <polygon
                      key={j}
                      className="ce-tm-hex"
                      points={pts}
                      style={{ "--r": j } as CSSProperties}
                    />
                  ))}
                  {GEO.twigs.map((t, i) => (
                    <path
                      key={i}
                      className="ce-tm-twig"
                      d={t.d}
                      pathLength={1}
                      style={{ "--r": t.ring } as CSSProperties}
                    />
                  ))}
                  {GEO.arms.map((d, i) => (
                    <path
                      key={i}
                      className="ce-tm-arm"
                      d={d}
                      pathLength={1}
                      style={{ "--k": i } as CSSProperties}
                    />
                  ))}
                </svg>

                <div className={`ce-tm-hub${hot ? " is-hot" : ""}`} aria-hidden="true">
                  {hot ?? currentLabel}
                </div>

                {GEO.nodes.map(({ def, x, y, ring }, i) => (
                  <button
                    key={def.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={theme === def.id}
                    aria-label={def.label}
                    className="ce-tm-item"
                    style={
                      { "--dx": `${x}px`, "--dy": `${y}px`, "--r": ring, "--k": i % ARMS } as CSSProperties
                    }
                    onClick={() => choose(def)}
                    onPointerMove={(e) => {
                      if (e.pointerType !== "mouse" || !armed.current || hot === def.label) return;
                      setHot(def.label);
                      schedulePreview(def);
                    }}
                    onPointerLeave={(e) => {
                      if (e.pointerType !== "mouse") return;
                      setHot(null);
                      schedulePreview(null);
                    }}
                    onFocus={() => {
                      setHot(def.label);
                      schedulePreview(def);
                    }}
                    onBlur={() => setHot(null)}
                  >
                    <ThemeDot base={def.base} palette={def.palette} size={32} />
                  </button>
                ))}
              </div>
            </div>
          </div>,
          document.body,
        )
      : null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={showLabel ? `${className} ce-tm-trigger ce-tm-trigger--label` : className}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title={label}
        aria-hidden={ariaHidden}
        tabIndex={tabIndex}
        onClick={() => (open ? close(false) : setOpen(true))}
      >
        <ThemeDot base={resolvedTheme} palette={palette} size={size} />
        {showLabel ? <span className="ce-tm-trigger-text">Giao diện</span> : null}
      </button>
      {popup}
    </>
  );
}
