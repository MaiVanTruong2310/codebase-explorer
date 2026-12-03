import type { ReactNode } from "react";
import { AssistantWidget } from "../../features/assistant/AssistantWidget";
import { SiteFooter } from "./SiteFooter";
import { SiteHeader } from "./SiteHeader";

export interface SiteLayoutProps {
  children: ReactNode;
  narrow?: boolean;
  hideFooter?: boolean;
  className?: string;
}

/** Khung bao chuẩn cho toàn bộ các trang Non-Core gồm skip-link, header, main và footer. */
export function SiteLayout({
  children,
  narrow = false,
  hideFooter = false,
  className = "",
}: SiteLayoutProps) {
  return (
    <div className={`site-shell ${className}`.trim()}>
      <a href="#main-content" className="skip-link">
        Bỏ qua tới nội dung chính
      </a>
      <SiteHeader />
      <main id="main-content" tabIndex={-1} className="site-main">
        {narrow ? <div className="site-container site-container--narrow">{children}</div> : children}
      </main>
      {!hideFooter ? <SiteFooter /> : null}
      <AssistantWidget />
    </div>
  );
}
