import { useCallback, useEffect, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent } from "react";

/**
 * Kéo (pan) và phóng to / thu nhỏ (zoom) cho một <svg> có viewBox cố định.
 *
 * - Lăn chuột hoặc chụm 2 ngón trên touchpad: zoom quanh vị trí con trỏ.
 * - Kéo bằng chuột, bút hoặc một ngón tay: di chuyển.
 * - Kéo quá DRAG_THRESHOLD_PX thì cú bấm sau đó bị bỏ qua, để thả chuột lên một node không
 *   chọn nhầm node đó; bấm bình thường (không kéo) vẫn chọn node như cũ.
 *
 * Biến đổi áp lên <g transform={transform}> bọc nội dung; toạ độ tính theo đơn vị của
 * viewBox nên đúng ở mọi kích thước khung.
 */

export interface PanZoomState {
  x: number;
  y: number;
  k: number;
}

const IDENTITY: PanZoomState = { x: 0, y: 0, k: 1 };
const DRAG_THRESHOLD_PX = 4;
const WHEEL_STEP = 0.0015;
const BUTTON_FACTOR = 1.25;

export function usePanZoom({ minScale = 0.4, maxScale = 4 } = {}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [view, setView] = useState<PanZoomState>(IDENTITY);
  const [dragging, setDragging] = useState(false);
  const viewRef = useRef(view);
  viewRef.current = view;
  const drag = useRef<{ id: number; sx: number; sy: number; vx: number; vy: number } | null>(null);
  const moved = useRef(false);

  const clamp = useCallback(
    (k: number) => Math.min(maxScale, Math.max(minScale, k)),
    [minScale, maxScale],
  );

  /** Toạ độ màn hình -> toạ độ viewBox của svg. */
  const toSvg = useCallback((clientX: number, clientY: number) => {
    const svg = svgRef.current;
    const ctm = svg?.getScreenCTM();
    if (!svg || !ctm) return { x: 0, y: 0 };
    const p = new DOMPoint(clientX, clientY).matrixTransform(ctm.inverse());
    return { x: p.x, y: p.y };
  }, []);

  /** Zoom sang tỉ lệ `k` mà điểm `p` (toạ độ viewBox) đứng yên trên màn hình. */
  const zoomAt = useCallback(
    (p: { x: number; y: number }, k: number) => {
      setView((v) => {
        const next = clamp(k);
        const r = next / v.k;
        return { k: next, x: p.x - (p.x - v.x) * r, y: p.y - (p.y - v.y) * r };
      });
    },
    [clamp],
  );

  // Lắng nghe wheel trực tiếp (passive: false) để chặn cuộn trang khi zoom trong khung.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const k = viewRef.current.k * Math.exp(-e.deltaY * WHEEL_STEP * (e.ctrlKey ? 4 : 1));
      zoomAt(toSvg(e.clientX, e.clientY), k);
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [toSvg, zoomAt]);

  const onPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const p = toSvg(e.clientX, e.clientY);
    drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, vx: p.x, vy: p.y };
    moved.current = false;
  };

  const onPointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    if (!moved.current) {
      if (Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < DRAG_THRESHOLD_PX) return;
      moved.current = true;
      setDragging(true);
      e.currentTarget.setPointerCapture(e.pointerId);
    }
    const p = toSvg(e.clientX, e.clientY);
    const dx = p.x - d.vx;
    const dy = p.y - d.vy;
    d.vx = p.x;
    d.vy = p.y;
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  };

  const endDrag = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (drag.current?.id !== e.pointerId) return;
    drag.current = null;
    setDragging(false);
  };

  /** Bỏ cú bấm ngay sau một lần kéo (gắn vào onClickCapture của svg). */
  const onClickCapture = (e: ReactMouseEvent<SVGSVGElement>) => {
    if (moved.current) {
      e.stopPropagation();
      moved.current = false;
    }
  };

  const zoomBy = useCallback(
    (factor: number) => {
      const svg = svgRef.current;
      const vb = svg?.viewBox.baseVal;
      const center = vb ? { x: vb.x + vb.width / 2, y: vb.y + vb.height / 2 } : { x: 0, y: 0 };
      zoomAt(center, viewRef.current.k * factor);
    },
    [zoomAt],
  );

  const reset = useCallback(() => setView(IDENTITY), []);

  return {
    svgRef,
    view,
    dragging,
    transform: `translate(${view.x} ${view.y}) scale(${view.k})`,
    svgProps: {
      ref: svgRef,
      onPointerDown,
      onPointerMove,
      onPointerUp: endDrag,
      onPointerCancel: endDrag,
      onClickCapture,
    },
    zoomIn: () => zoomBy(BUTTON_FACTOR),
    zoomOut: () => zoomBy(1 / BUTTON_FACTOR),
    reset,
  };
}
