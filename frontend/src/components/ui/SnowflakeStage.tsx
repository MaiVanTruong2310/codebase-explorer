import { useId } from "react";
import { FLAKE } from "./snowflake";

/**
 * Bông tuyết theo "giai đoạn mọc", dùng chung hình học với logo:
 *   0: chỉ nút tâm · 1: 3 nhánh (chữ Y) · 2: đủ 6 nhánh
 *   3: 6 nhánh, 3 nhánh xen kẽ có tách đôi · 4: đủ (giống logo).
 * `broken`: bỏ một nhánh và vẽ mẩu gãy (trang 404). Chỉ để trang trí (aria-hidden).
 */
export type FlakeStage = 0 | 1 | 2 | 3 | 4;

const ALL = [0, 1, 2, 3, 4, 5];

/** Nhánh chính hiện ở mỗi giai đoạn. */
const SPOKES_BY_STAGE: Record<FlakeStage, number[]> = {
  0: [],
  1: [0, 2, 4],
  2: ALL,
  3: ALL,
  4: ALL,
};

/** Nhánh có tách đôi ở mỗi giai đoạn. */
const TWIGS_BY_STAGE: Record<FlakeStage, number[]> = {
  0: [],
  1: [],
  2: [],
  3: [0, 2, 4],
  4: ALL,
};

export function SnowflakeStage({
  stage,
  size = 28,
  broken = false,
  className = "",
}: {
  stage: FlakeStage;
  size?: number;
  broken?: boolean;
  className?: string;
}) {
  const gradId = useId();
  const paint = `url(#${gradId})`;
  const spokes = SPOKES_BY_STAGE[stage].filter((k) => !(broken && k === 1));
  const twigged = TWIGS_BY_STAGE[stage].filter((k) => spokes.includes(k));
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      fill="none"
      className={`ce-flake-stage ${className}`.trim()}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={gradId} x1="8" y1="8" x2="56" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="var(--brand-1)" />
          <stop offset="0.55" stopColor="var(--brand-2)" />
          <stop offset="1" stopColor="var(--brand-3)" />
        </linearGradient>
      </defs>
      <g stroke={paint} strokeLinecap="round">
        {spokes.map((k) => {
          const [a, b] = FLAKE.spokes[k];
          return <line key={`s${k}`} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} strokeWidth={3} />;
        })}
        {twigged.flatMap((k) =>
          [0, 1].map((j) => {
            const [a, b] = FLAKE.twigs[k * 2 + j];
            return (
              <line key={`t${k}-${j}`} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} strokeWidth={2.4} />
            );
          }),
        )}
        {broken ? (
          // Mẩu nhánh gãy: một đoạn ngắn lệch khỏi trục, rơi ra ngoài.
          <>
            <line x1={35.6} y1={29.9} x2={41} y2={26.8} strokeWidth={3} />
            <line x1={47} y1={25.5} x2={54} y2={24} strokeWidth={3} strokeDasharray="2 3" />
          </>
        ) : null}
      </g>
      <g fill={paint}>
        <circle cx={32} cy={32} r={stage === 0 ? 5 : 4.2} />
        {spokes.map((k) => {
          const [x, y] = FLAKE.tips[k];
          return <circle key={`p${k}`} cx={x} cy={y} r={3} />;
        })}
        {twigged.flatMap((k) =>
          [0, 1].map((j) => {
            const [x, y] = FLAKE.buds[k * 2 + j];
            return <circle key={`b${k}-${j}`} cx={x} cy={y} r={2.1} />;
          }),
        )}
      </g>
    </svg>
  );
}
