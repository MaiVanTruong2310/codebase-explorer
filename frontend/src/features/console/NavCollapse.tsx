import { useCallback, useEffect, useState } from "react";
import { SidebarIcon } from "../../components/ui/Icons";

/**
 * Ẩn/hiện menu trái của console và khu Operator (màn rộng; màn hẹp đã có ngăn kéo riêng).
 *
 * - Trạng thái nhớ trong localStorage (mỗi khu một khoá) để lần sau mở lại đúng như cũ.
 * - Phím tắt Ctrl/Cmd + B, bỏ qua khi đang gõ trong ô nhập để không đụng phím in đậm.
 * - localStorage có thể bị chặn (cửa sổ ẩn danh, tắt dữ liệu trang): luôn bọc try/catch và vẫn
 *   dùng được trong phiên hiện tại.
 */

function read(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function write(key: string, value: boolean): void {
  try {
    window.localStorage.setItem(key, value ? "1" : "0");
  } catch {
    // Không lưu được thì thôi: trạng thái chỉ còn trong phiên này.
  }
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
}

export function useNavCollapsed(storageKey: string): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(() => read(storageKey));

  const toggle = useCallback(() => {
    setCollapsed((prev) => {
      write(storageKey, !prev);
      return !prev;
    });
  }, [storageKey]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      if (event.key.toLowerCase() !== "b" || isTypingTarget(event.target)) return;
      event.preventDefault();
      toggle();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggle]);

  return [collapsed, toggle];
}

export function NavCollapseButton({
  collapsed,
  onToggle,
  controls,
}: {
  collapsed: boolean;
  onToggle: () => void;
  /** id của phần tử <nav> được ẩn/hiện. */
  controls: string;
}) {
  const label = collapsed ? "Hiện menu" : "Ẩn menu";
  return (
    <button
      type="button"
      className="ce-console-navtoggle"
      aria-expanded={!collapsed}
      aria-controls={controls}
      aria-keyshortcuts="Control+B Meta+B"
      title={`${label} (Ctrl+B)`}
      onClick={onToggle}
    >
      <SidebarIcon size={16} />
      <span className="sr-only">{label}</span>
    </button>
  );
}
