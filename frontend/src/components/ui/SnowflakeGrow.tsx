import { useId } from "react";
import { FLAKE } from "./snowflake";

/**
 * Bông tuyết "mọc" từ tâm ra khi tải trang, đúng thứ tự lan theo tầng của impact:
 * nút tâm → 6 nhánh → nhánh phụ tách đôi → nút đầu nhánh. Sau đó xoay rất chậm.
 * Chỉ để trang trí (aria-hidden). Chuyển động tắt khi prefers-reduced-motion (CSS).
 */
export function SnowflakeGrow({ className = "" }: { className?: string }) {
  const gradId = useId();
  const paint = `url(#${gradId})`;
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      className={`ce-flake-grow ${className}`.trim()}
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
      <g className="ce-flake-spin">
        <g stroke={paint} strokeLinecap="round">
          {FLAKE.spokes.map(([a, b], i) => (
            <line
              key={`s${i}`}
              className="ce-flake-edge ce-flake-edge--spoke"
              x1={a[0]}
              y1={a[1]}
              x2={b[0]}
              y2={b[1]}
              pathLength={1}
              strokeWidth={1.6}
              style={{ animationDelay: `${0.25 + i * 0.05}s` }}
            />
          ))}
          {FLAKE.twigs.map(([a, b], i) => (
            <line
              key={`t${i}`}
              className="ce-flake-edge ce-flake-edge--twig"
              x1={a[0]}
              y1={a[1]}
              x2={b[0]}
              y2={b[1]}
              pathLength={1}
              strokeWidth={1.2}
              style={{ animationDelay: `${0.75 + Math.floor(i / 2) * 0.05}s` }}
            />
          ))}
        </g>
        <g fill={paint}>
          <circle className="ce-flake-node" cx={32} cy={32} r={3} style={{ animationDelay: "0s" }} />
          {FLAKE.tips.map(([x, y], i) => (
            <circle
              key={`p${i}`}
              className="ce-flake-node"
              cx={x}
              cy={y}
              r={1.9}
              style={{ animationDelay: `${0.7 + i * 0.05}s` }}
            />
          ))}
          {FLAKE.buds.map(([x, y], i) => (
            <circle
              key={`b${i}`}
              className="ce-flake-node"
              cx={x}
              cy={y}
              r={1.3}
              style={{ animationDelay: `${1.1 + Math.floor(i / 2) * 0.05}s` }}
            />
          ))}
        </g>
      </g>
    </svg>
  );
}
