import type { HTMLAttributes } from "react";

export type BadgeVariant =
  | "neutral"
  | "accent"
  | "success"
  | "warn"
  | "danger"
  | "kind-directory"
  | "kind-file"
  | "kind-class"
  | "kind-function"
  | "kind-method"
  | "kind-mcp"
  | "conf-high"
  | "conf-medium"
  | "conf-low";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  size?: "sm" | "md";
  mono?: boolean;
  dot?: boolean;
}

/** Huy hiệu trạng thái, loại symbol AST/MCP và mức độ tin cậy cạnh đồ thị. */
export function Badge({
  variant = "neutral",
  size = "sm",
  mono = false,
  dot = false,
  className = "",
  children,
  ...rest
}: BadgeProps) {
  const classes = [
    "ce-badge",
    `ce-badge--${variant}`,
    `ce-badge--${size}`,
    mono ? "ce-badge--mono" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span className={classes} {...rest}>
      {dot ? <span className="ce-badge-dot" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
