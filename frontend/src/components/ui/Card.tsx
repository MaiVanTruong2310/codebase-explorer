import type { HTMLAttributes } from "react";

export type CardVariant = "default" | "elevated" | "interactive" | "muted" | "accent";
export type CardPadding = "none" | "sm" | "md" | "lg";

export interface CardProps extends HTMLAttributes<HTMLElement> {
  as?: "div" | "section" | "article" | "aside";
  variant?: CardVariant;
  padding?: CardPadding;
}

/** Khung thẻ chuẩn Technical Cartography với viền 1px và nền bề mặt. */
export function Card({
  as = "div",
  variant = "default",
  padding = "md",
  className = "",
  children,
  ...rest
}: CardProps) {
  const Tag = as;
  const classes = `ce-card ce-card--${variant} ce-card--pad-${padding} ${className}`.trim();
  return (
    <Tag className={classes} {...rest}>
      {children}
    </Tag>
  );
}

export function CardHeader({ className = "", children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`ce-card-header ${className}`.trim()} {...rest}>
      {children}
    </div>
  );
}

export interface CardTitleProps extends HTMLAttributes<HTMLHeadingElement> {
  as?: "h1" | "h2" | "h3" | "h4";
}

export function CardTitle({ as = "h3", className = "", children, ...rest }: CardTitleProps) {
  const Heading = as;
  return (
    <Heading className={`ce-card-title ${className}`.trim()} {...rest}>
      {children}
    </Heading>
  );
}

export function CardDescription({ className = "", children, ...rest }: HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p className={`ce-card-desc ${className}`.trim()} {...rest}>
      {children}
    </p>
  );
}

export function CardContent({ className = "", children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`ce-card-content ${className}`.trim()} {...rest}>
      {children}
    </div>
  );
}

export function CardFooter({ className = "", children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`ce-card-footer ${className}`.trim()} {...rest}>
      {children}
    </div>
  );
}
