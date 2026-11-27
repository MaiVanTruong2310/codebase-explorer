import { useRef, type HTMLAttributes, type PointerEvent, type ReactNode } from "react";

export interface SpotlightCardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  /** Biến thể độ nhấn của thẻ Bento / Showcase. */
  variant?: "default" | "accent" | "muted";
  /** Hiển thị viền ánh sáng Border Beam mảnh chạy quanh thẻ. */
  beam?: boolean;
}

/**
 * Thẻ tương tác kiểu Dev Tools (học ý tưởng từ Aceternity UI & Magic UI):
 * theo dõi vị trí con trỏ chuột qua CSS custom properties --spot-x / --spot-y
 * để chiếu quầng sáng dịu mà không gây re-render React.
 */
export function SpotlightCard({
  children,
  className = "",
  variant = "default",
  beam = false,
  onPointerMove,
  ...rest
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement | null>(null);

  function handlePointerMove(event: PointerEvent<HTMLDivElement>) {
    const el = ref.current;
    if (el && event.pointerType !== "touch") {
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--spot-x", `${event.clientX - rect.left}px`);
      el.style.setProperty("--spot-y", `${event.clientY - rect.top}px`);
    }
    onPointerMove?.(event);
  }

  const classes = [
    "ce-spot-card",
    `ce-spot-card--${variant}`,
    beam ? "ce-spot-card--beam" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div
      ref={ref}
      className={classes}
      onPointerMove={handlePointerMove}
      {...rest}
    >
      <div className="ce-spot-card-inner">{children}</div>
    </div>
  );
}
