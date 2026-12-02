import { useIsFetching, useIsMutating } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { SnowflakeLoader } from "./SnowflakeLoader";

/**
 * Chip nổi ở góc dưới trái khi đang tải dữ liệu từ máy chủ. Chỉ hiện nếu việc tải kéo dài quá
 * SHOW_AFTER_MS (các lần tải nhanh không nhấp nháy) và đã hiện thì giữ tối thiểu HOLD_MS để
 * mắt kịp thấy bông tuyết nở.
 */

const SHOW_AFTER_MS = 400;
const HOLD_MS = 700;

export function FetchChip() {
  const busy = useIsFetching() + useIsMutating() > 0;
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (busy) {
      const timer = window.setTimeout(() => setVisible(true), SHOW_AFTER_MS);
      return () => window.clearTimeout(timer);
    }
    if (!visible) return undefined;
    const timer = window.setTimeout(() => setVisible(false), HOLD_MS);
    return () => window.clearTimeout(timer);
  }, [busy, visible]);

  if (!visible) return null;
  return (
    <div className="ce-fetch-chip" role="status" aria-live="polite">
      <SnowflakeLoader size={20} />
      <span>Đang tải dữ liệu…</span>
    </div>
  );
}
