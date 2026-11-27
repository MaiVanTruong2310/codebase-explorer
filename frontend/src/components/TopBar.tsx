import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { Link } from "../app/router";
import { useInConsole } from "../features/console/ConsoleContext";
import { useExplorer } from "../state/explorer";
import "../styles/pages-auth.css";
import { NavButtons } from "./NavButtons";
import { BrandMark } from "./ui/Icons";

/**
 * Thanh trên cùng của Explorer: nút về danh sách repo, nội dung riêng của trang, tài khoản.
 * Trong console (đã có thanh điều hướng và tài khoản riêng) thì ẩn liên kết marketing và
 * khối tài khoản, chỉ giữ phần thao tác với repo.
 */
export function TopBar({ children }: { children?: ReactNode }) {
  const inConsole = useInConsole();
  const openRepo = useExplorer((s) => s.openRepo);
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, enabled: !inConsole });
  return (
    <header className={`topbar${inConsole ? " topbar--console" : ""}`}>
      <NavButtons />
      <button className="brand" onClick={() => openRepo(null)} title="Danh sách repo">
        {inConsole ? (
          <span>← Danh sách repo</span>
        ) : (
          <>
            <BrandMark size={22} />
            Codebase Explorer
          </>
        )}
      </button>
      {children}
      <span className="spacer" />
      {inConsole ? null : (
        <>
          <nav className="ce-topbar-links" aria-label="Quay lại trang thông tin">
            <Link to="/" className="ce-topbar-link">
              Trang chủ
            </Link>
            <Link to="/docs" className="ce-topbar-link ce-topbar-link--secondary">
              Tài liệu
            </Link>
            <Link to="/pricing" className="ce-topbar-link ce-topbar-link--secondary">
              Bảng giá
            </Link>
            <Link to="/console" className="ce-topbar-link">
              Console
            </Link>
          </nav>
          {me.data && (
            <span className="account" title="Chưa có đăng nhập: mọi thao tác chạy dưới tài khoản test">
              <span className="account-dot" aria-hidden />
              {me.data.email}
              <span className="tag">test</span>
            </span>
          )}
          {me.error && <span className="tag tag-error">Mất kết nối backend</span>}
        </>
      )}
    </header>
  );
}
