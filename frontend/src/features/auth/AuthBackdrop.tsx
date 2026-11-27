import type { CSSProperties } from "react";
import { type FlakeStage, SnowflakeStage } from "../../components/ui/SnowflakeStage";

/**
 * Nền "chòm sao đồ thị" cho trang đăng nhập / đăng ký: bông tuyết ở nhiều giai đoạn mọc,
 * nối với nhau bằng cạnh mảnh như một đồ thị gọi hàm; vài cạnh có xung sáng chạy dọc như
 * lời gọi đang lan. Toạ độ theo % (0..100) để co giãn theo khung; vùng giữa để trống cho form.
 * Chỉ trang trí (aria-hidden); chuyển động tắt khi prefers-reduced-motion.
 *
 * Phản ứng theo form: `progress` (0..1) là tỉ lệ ô đã điền hợp lệ; số cạnh sáng tăng theo,
 * lan từ cụm bên trái sang phải theo thứ tự EDGES, nút ở đầu cạnh sáng cũng sáng theo.
 * `complete` (đăng nhập / đăng ký thành công): cả đồ thị sáng bừng một lượt.
 */

interface StarNode {
  x: number;
  y: number;
  size: number;
  stage: FlakeStage;
}

const NODES: StarNode[] = [
  { x: 6, y: 14, size: 34, stage: 4 },
  { x: 19, y: 6, size: 16, stage: 2 },
  { x: 13, y: 36, size: 22, stage: 3 },
  { x: 4, y: 60, size: 18, stage: 1 },
  { x: 11, y: 84, size: 30, stage: 4 },
  { x: 28, y: 94, size: 14, stage: 0 },
  { x: 40, y: 4, size: 14, stage: 1 },
  { x: 60, y: 95, size: 18, stage: 2 },
  { x: 73, y: 8, size: 24, stage: 3 },
  { x: 90, y: 17, size: 36, stage: 4 },
  { x: 96, y: 42, size: 16, stage: 1 },
  { x: 86, y: 63, size: 26, stage: 3 },
  { x: 95, y: 87, size: 20, stage: 2 },
  { x: 74, y: 92, size: 14, stage: 0 },
];

/** Cạnh giữa hai nút; `weak` vẽ nét đứt như cạnh tin cậy thấp, `pulse` có xung sáng. */
const EDGES: { a: number; b: number; weak?: boolean; pulse?: boolean }[] = [
  { a: 0, b: 1 },
  { a: 0, b: 2, pulse: true },
  { a: 2, b: 3, weak: true },
  { a: 3, b: 4 },
  { a: 4, b: 5, weak: true },
  { a: 1, b: 6 },
  { a: 6, b: 8, weak: true },
  { a: 8, b: 9, pulse: true },
  { a: 9, b: 10 },
  { a: 10, b: 11, weak: true },
  { a: 11, b: 12, pulse: true },
  { a: 12, b: 13 },
  { a: 13, b: 7, weak: true },
  { a: 7, b: 5 },
];

/** Thời gian nên chờ sau khi thành công để hiệu ứng sáng bừng kịp hiện (ms). */
export const BACKDROP_COMPLETE_MS = 600;

/** true nếu người dùng chọn giảm chuyển động (khi đó không cần chờ hiệu ứng). */
export function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function AuthBackdrop({
  progress = 0,
  complete = false,
}: {
  progress?: number;
  complete?: boolean;
}) {
  const ratio = Math.min(1, Math.max(0, Number.isFinite(progress) ? progress : 0));
  const litEdges = complete ? EDGES.length : Math.round(ratio * EDGES.length);
  const litNodes = new Set<number>();
  EDGES.slice(0, litEdges).forEach(({ a, b }) => {
    litNodes.add(a);
    litNodes.add(b);
  });

  return (
    <div
      className={`ce-auth-backdrop${complete ? " is-complete" : ""}`}
      aria-hidden="true"
      data-lit={litEdges}
    >
      <svg className="ce-auth-backdrop-edges" viewBox="0 0 100 100" preserveAspectRatio="none">
        {EDGES.map(({ a, b, weak, pulse }, i) => {
          const p = NODES[a];
          const q = NODES[b];
          return (
            <g key={`${a}-${b}`}>
              <line
                x1={p.x}
                y1={p.y}
                x2={q.x}
                y2={q.y}
                className={[
                  "ce-backdrop-edge",
                  weak ? "ce-backdrop-edge--weak" : "",
                  i < litEdges ? "is-lit" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                vectorEffect="non-scaling-stroke"
              />
              {pulse ? (
                <line
                  x1={p.x}
                  y1={p.y}
                  x2={q.x}
                  y2={q.y}
                  pathLength={100}
                  className="ce-backdrop-pulse"
                  vectorEffect="non-scaling-stroke"
                  style={{ animationDelay: `${i * 1.3}s` }}
                />
              ) : null}
            </g>
          );
        })}
      </svg>

      {NODES.map((n, i) => (
        <span
          key={`${n.x}-${n.y}`}
          className={`ce-backdrop-flake${litNodes.has(i) ? " is-lit" : ""}`}
          style={
            {
              left: `${n.x}%`,
              top: `${n.y}%`,
              animationDelay: `${(i % 5) * -2.1}s`,
              animationDuration: `${9 + (i % 4) * 2}s`,
            } as CSSProperties
          }
        >
          <SnowflakeStage stage={n.stage} size={n.size} />
        </span>
      ))}
    </div>
  );
}
