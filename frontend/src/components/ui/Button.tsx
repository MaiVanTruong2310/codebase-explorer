import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "../../app/router";

export type ButtonVariant = "primary" | "secondary" | "soft" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

/** Nút bấm tiêu chuẩn hỗ trợ trạng thái loading và biến thể thiết kế đồng bộ. */
export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  fullWidth = false,
  leftIcon,
  rightIcon,
  type = "button",
  disabled,
  className = "",
  children,
  ...rest
}: ButtonProps) {
  const classes = [
    "ce-btn",
    `ce-btn--${variant}`,
    `ce-btn--${size}`,
    fullWidth ? "ce-btn--full" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={classes}
      {...rest}
    >
      {loading ? <span className="ce-spinner-dot" aria-hidden="true" /> : leftIcon}
      <span>{children}</span>
      {!loading ? rightIcon : null}
    </button>
  );
}

export interface ButtonLinkProps {
  to: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
  className?: string;
  children: ReactNode;
  title?: string;
  "aria-label"?: string;
  replace?: boolean;
  onClick?: () => void;
}

/** Liên kết SPA mang hình dáng nút bấm chuẩn xác về ngữ nghĩa HTML. */
export function ButtonLink({
  to,
  variant = "primary",
  size = "md",
  fullWidth = false,
  leftIcon,
  rightIcon,
  className = "",
  children,
  title,
  "aria-label": ariaLabel,
  replace,
  onClick,
}: ButtonLinkProps) {
  const classes = [
    "ce-btn",
    `ce-btn--${variant}`,
    `ce-btn--${size}`,
    fullWidth ? "ce-btn--full" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <Link
      to={to}
      replace={replace}
      title={title}
      aria-label={ariaLabel}
      className={classes}
      onClick={onClick}
    >
      {leftIcon}
      <span>{children}</span>
      {rightIcon}
    </Link>
  );
}
