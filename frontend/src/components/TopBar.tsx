import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { useExplorer } from "../state/explorer";
import { NavButtons } from "./NavButtons";

/** Thanh trên cùng duy nhất: tên ứng dụng, nội dung riêng của trang, tài khoản. */
export function TopBar({ children }: { children?: ReactNode }) {
  const openRepo = useExplorer((s) => s.openRepo);
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  return (
    <header className="topbar">
      <NavButtons />
      <button className="brand" onClick={() => openRepo(null)} title="Danh sách repo">
        <span className="brand-mark" aria-hidden />
        Codebase Explorer
      </button>
      {children}
      <span className="spacer" />
      {me.data && (
        <span className="account" title="Chưa có đăng nhập: mọi thao tác chạy dưới tài khoản test">
          <span className="account-dot" aria-hidden />
          {me.data.email}
          <span className="tag">test</span>
        </span>
      )}
      {me.error && <span className="tag tag-error">Mất kết nối backend</span>}
    </header>
  );
}
