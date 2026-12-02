import { useEffect, useState } from "react";
import { ChevronUpIcon } from "../../components/ui/Icons";

/**
 * Nút "Lên đầu trang" nổi ở góc vùng nội dung, chỉ hiện khi đã cuộn xuống khá sâu.
 * Theo dõi đúng phần tử cuộn của console (không phải cửa sổ) và cuộn mượt, trừ khi người dùng
 * đã chọn giảm chuyển động.
 */

const SHOW_AFTER_PX = 480;

export function ScrollTopButton({ targetId }: { targetId: string }) {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = document.getElementById(targetId);
    if (!el) return undefined;
    const onScroll = () => setVisible(el.scrollTop > SHOW_AFTER_PX);
    onScroll();
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, [targetId]);

  if (!visible) return null;

  return (
    <button
      type="button"
      className="ce-console-scrolltop"
      title="Lên đầu trang"
      onClick={() => {
        const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        document
          .getElementById(targetId)
          ?.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
      }}
    >
      <ChevronUpIcon size={16} />
      <span className="sr-only">Lên đầu trang</span>
    </button>
  );
}
