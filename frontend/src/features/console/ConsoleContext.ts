import { createContext, useContext } from "react";

/**
 * true khi đang render bên trong khung console. Các thành phần dùng chung với Demo Sandbox
 * (TopBar của Explorer) dựa vào đây để ẩn liên kết marketing, vì console đã có thanh điều
 * hướng riêng.
 */
export const InConsoleContext = createContext(false);

export function useInConsole(): boolean {
  return useContext(InConsoleContext);
}
