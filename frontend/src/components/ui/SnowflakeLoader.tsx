import { useId } from "react";
import { FLAKE } from "./snowflake";

/**
 * Hiệu ứng đang tải: bông tuyết nở dần. Cùng hình học với logo (BrandMark): nút tâm hiện ra,
 * 6 nhánh mọc ra từ tâm, nhánh phụ tách đôi ở giữa, rồi các nụ ở đầu nhánh nở nốt; giữ một
 * lúc, mờ đi và nở lại. Mỗi nhánh lệch nhau một nhịp nên trông như sóng lan quanh bông tuyết.
 *
 * Chỉ vẽ bằng CSS (styles/loader.css), không có JavaScript chạy theo từng khung hình. Khi người
 * dùng chọn giảm chuyển động thì hiện bông tuyết nguyên vẹn, tĩnh.
 *
 * `label` có thì đọc cho trình đọc màn hình (role="status"); không có thì chỉ để trang trí.
 */
export function SnowflakeLoader({
  size = 28,
  label,
  className = "",
}: {
  size?: number;
  label?: string;
  className?: string;
}) {
  const gradId = useId();
  const paint = `url(#${gradId})`;
  // Thứ tự nhánh để làm độ trễ: nhánh k nở sau nhánh k-1 một nhịp.
  const delay = (i: number) => ({ "--i": i }) as React.CSSProperties;
  return (
    <span
      className={`ce-snow-loader ${className}`.trim()}
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      style={{ width: size, height: size }}
    >
      <svg viewBox="0 0 64 64" width={size} height={size} fill="none" focusable="false">
        <defs>
          <linearGradient id={gradId} x1="8" y1="8" x2="56" y2="56" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="var(--brand-1)" />
            <stop offset="0.55" stopColor="var(--brand-2)" />
            <stop offset="1" stopColor="var(--brand-3)" />
          </linearGradient>
        </defs>
        <g stroke={paint} strokeLinecap="round">
          {FLAKE.spokes.map(([a, b], i) => (
            <line
              key={`s${b[0]},${b[1]}`}
              className="ce-sl-spoke"
              style={delay(i)}
              pathLength={1}
              x1={a[0]}
              y1={a[1]}
              x2={b[0]}
              y2={b[1]}
              strokeWidth={3}
            />
          ))}
          {FLAKE.twigs.map(([a, b], i) => (
            <line
              key={`t${b[0]},${b[1]}`}
              className="ce-sl-twig"
              style={delay(Math.floor(i / 2))}
              pathLength={1}
              x1={a[0]}
              y1={a[1]}
              x2={b[0]}
              y2={b[1]}
              strokeWidth={2.4}
            />
          ))}
        </g>
        <g fill={paint}>
          <circle className="ce-sl-core" cx={32} cy={32} r={4.2} />
          {FLAKE.tips.map(([x, y], i) => (
            <circle
              key={`p${x},${y}`}
              className="ce-sl-tip"
              style={delay(i)}
              cx={x}
              cy={y}
              r={3}
            />
          ))}
          {FLAKE.buds.map(([x, y], i) => (
            <circle
              key={`b${x},${y}`}
              className="ce-sl-bud"
              style={delay(Math.floor(i / 2))}
              cx={x}
              cy={y}
              r={2.1}
            />
          ))}
        </g>
      </svg>
    </span>
  );
}

/** Màn hình chờ cả trang: bông tuyết lớn nở dần giữa vùng nội dung. */
export function PageLoader({
  label = "Đang tải…",
  boot = false,
}: {
  label?: string;
  /** true: phủ kín màn hình (lúc mở app). */
  boot?: boolean;
}) {
  return (
    <div
      className={`ce-pageloader${boot ? " ce-pageloader--boot" : ""}`}
      role="status"
      aria-live="polite"
    >
      <SnowflakeLoader size={72} />
      <span className="ce-pageloader-label">{label}</span>
    </div>
  );
}
