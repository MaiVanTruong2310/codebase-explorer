import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { type CropRect } from "./Avatar";
import { Button } from "./Button";

/** Cạnh khung xem trước, đơn vị pixel màn hình. */
const VIEW = 288;
const MAX_ZOOM = 4;
const KEY_STEP = 12;

interface Props {
  image: HTMLImageElement;
  busy?: boolean;
  onCancel: () => void;
  /** Gọi với vùng cắt (theo pixel ảnh gốc) khi người dùng bấm Lưu. */
  onConfirm: (crop: CropRect) => void;
}

/**
 * Hộp thoại cắt ảnh đại diện: kéo để dời ảnh, thanh trượt (hoặc phím +/-) để phóng to, khung
 * tròn cho thấy phần sẽ hiện. Ảnh luôn phủ kín khung nên vùng cắt không bao giờ lọt ra ngoài.
 */
export function AvatarCropDialog({ image, busy = false, onCancel, onConfirm }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const natural = { w: image.naturalWidth, h: image.naturalHeight };
  const baseScale = VIEW / Math.min(natural.w, natural.h);

  const [zoom, setZoom] = useState(1);
  const scale = baseScale * zoom;
  // Vị trí góc trên trái của ảnh trong khung, ban đầu căn giữa.
  const [offset, setOffset] = useState(() => ({
    x: (VIEW - natural.w * baseScale) / 2,
    y: (VIEW - natural.h * baseScale) / 2,
  }));

  const clamp = useCallback(
    (x: number, y: number, s: number) => ({
      x: Math.min(0, Math.max(VIEW - natural.w * s, x)),
      y: Math.min(0, Math.max(VIEW - natural.h * s, y)),
    }),
    [natural.w, natural.h],
  );

  useEffect(() => {
    const ctx = canvasRef.current?.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, VIEW, VIEW);
    ctx.drawImage(image, offset.x, offset.y, natural.w * scale, natural.h * scale);
  }, [image, offset, scale, natural.w, natural.h]);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel]);

  function changeZoom(next: number) {
    const z = Math.min(MAX_ZOOM, Math.max(1, next));
    const s = baseScale * z;
    // Giữ nguyên điểm đang nằm giữa khung khi phóng to hoặc thu nhỏ.
    const cx = (VIEW / 2 - offset.x) / scale;
    const cy = (VIEW / 2 - offset.y) / scale;
    setZoom(z);
    setOffset(clamp(VIEW / 2 - cx * s, VIEW / 2 - cy * s, s));
  }

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY };
  }

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const last = drag.current;
    if (!last) return;
    const dx = e.clientX - last.x;
    const dy = e.clientY - last.y;
    drag.current = { x: e.clientX, y: e.clientY };
    setOffset((o) => clamp(o.x + dx, o.y + dy, scale));
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [KEY_STEP, 0],
      ArrowRight: [-KEY_STEP, 0],
      ArrowUp: [0, KEY_STEP],
      ArrowDown: [0, -KEY_STEP],
    };
    const move = moves[e.key];
    if (move) {
      e.preventDefault();
      setOffset((o) => clamp(o.x + move[0], o.y + move[1], scale));
    } else if (e.key === "+" || e.key === "=") {
      changeZoom(zoom + 0.2);
    } else if (e.key === "-") {
      changeZoom(zoom - 0.2);
    }
  }

  function confirm() {
    onConfirm({ x: -offset.x / scale, y: -offset.y / scale, size: VIEW / scale });
  }

  return (
    <div className="ce-crop-backdrop" role="presentation">
      <div className="ce-crop-dialog" role="dialog" aria-modal="true" aria-label="Cắt ảnh đại diện">
        <h2 className="ce-crop-title">Cắt ảnh đại diện</h2>
        <div
          className="ce-crop-stage"
          style={{ width: VIEW, height: VIEW }}
          tabIndex={0}
          aria-label="Khung cắt: kéo hoặc dùng phím mũi tên để dời ảnh, phím + và - để phóng to"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={() => (drag.current = null)}
          onPointerCancel={() => (drag.current = null)}
          onKeyDown={onKeyDown}
        >
          <canvas ref={canvasRef} width={VIEW} height={VIEW} />
          <div className="ce-crop-mask" aria-hidden="true" />
        </div>
        <label className="ce-crop-zoom">
          <span>Phóng to</span>
          <input
            type="range"
            min={1}
            max={MAX_ZOOM}
            step={0.01}
            value={zoom}
            onChange={(e) => changeZoom(Number(e.target.value))}
          />
        </label>
        <div className="ce-crop-actions">
          <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={onCancel}>
            Huỷ
          </Button>
          <Button type="button" variant="primary" size="sm" disabled={busy} onClick={confirm}>
            {busy ? "Đang tải…" : "Lưu ảnh"}
          </Button>
        </div>
      </div>
    </div>
  );
}
