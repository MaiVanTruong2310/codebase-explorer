import { useEffect, useState } from "react";
import manifest from "./snow-fox.json";
import sheetUrl from "./snow-fox.webp";
import "../../styles/mascot.css";

/**
 * Mascot cáo tuyết: một sprite sheet (`snow-fox.webp`) gồm nhiều hàng, mỗi hàng là một trạng
 * thái. `snow-fox.json` khai báo kích thước khung, số khung và thời lượng từng khung (ms), do
 * `scripts/mascot/build_sprite.py` sinh ra từ ảnh nguồn, đừng sửa tay. Ý tưởng sprite sheet kèm
 * manifest lấy theo cách làm "pet" của Codex, phần mã tự viết.
 *
 * Trạng thái gợi ý cho chatbot: `idle` khi chờ, `thinking` khi đang xử lý, `talking` khi đang
 * trả lời, `wave` khi chào, `oops` khi lỗi. Khi người dùng bật "giảm chuyển động" thì chỉ
 * hiện khung đầu của trạng thái, không chạy hoạt hình.
 */

export type MascotState = "idle" | "thinking" | "talking" | "wave" | "oops";

type StateInfo = { row: number; frames: number; durationsMs: number[] };

const STATES: Record<MascotState, StateInfo> = manifest.states;
const ROWS = Object.keys(manifest.states).length;

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => window.matchMedia(REDUCED_MOTION).matches);
  useEffect(() => {
    const query = window.matchMedia(REDUCED_MOTION);
    const onChange = () => setReduced(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

/** Số thứ tự khung đang hiện: đổi khung theo `durationsMs`, về khung 0 khi đổi trạng thái. */
function useSpriteFrame(info: StateInfo, playing: boolean): number {
  const [frame, setFrame] = useState(0);
  useEffect(() => {
    setFrame(0);
    if (!playing || info.frames < 2) return undefined;
    let index = 0;
    let timer = 0;
    const tick = () => {
      index = (index + 1) % info.frames;
      setFrame(index);
      timer = window.setTimeout(tick, info.durationsMs[index]);
    };
    timer = window.setTimeout(tick, info.durationsMs[0]);
    return () => window.clearTimeout(timer);
  }, [info, playing]);
  // Một lượt render sau khi đổi trạng thái vẫn còn số khung cũ, nên kẹp lại cho an toàn.
  return Math.min(frame, info.frames - 1);
}

export type MascotProps = {
  state?: MascotState;
  /** Chiều cao hiển thị (px); chiều rộng tính theo tỉ lệ khung. */
  height?: number;
  /** Mô tả cho trình đọc màn hình. */
  label?: string;
  className?: string;
  /** Có thì mascot là một nút bấm (ví dụ mở khung chat). */
  onClick?: () => void;
};

export function Mascot({
  state = "idle",
  height = 160,
  label = "Cáo tuyết, trợ lý của Codebase Explorer",
  className,
  onClick,
}: MascotProps) {
  const info = STATES[state];
  const reduced = usePrefersReducedMotion();
  const frame = useSpriteFrame(info, !reduced);

  const scale = height / manifest.frameHeight;
  const width = manifest.frameWidth * scale;
  const sprite = (
    <span
      className="mascot-sprite"
      aria-hidden="true"
      style={{
        backgroundImage: `url(${sheetUrl})`,
        backgroundSize: `${width * manifest.columns}px ${height * ROWS}px`,
        backgroundPosition: `${-frame * width}px ${-info.row * height}px`,
      }}
    />
  );
  const box = { width, height };
  const classes = ["mascot", onClick ? "mascot-button" : "", className ?? ""].filter(Boolean);

  return onClick ? (
    <button
      type="button"
      className={classes.join(" ")}
      style={box}
      aria-label={label}
      onClick={onClick}
    >
      {sprite}
    </button>
  ) : (
    <div className={classes.join(" ")} style={box} role="img" aria-label={label}>
      {sprite}
    </div>
  );
}
