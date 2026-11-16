import { useEffect } from "react";
import { type NavEntry, goBack, goForward, useExplorer } from "../state/explorer";

function describe(entry: NavEntry | null | undefined): string {
  if (!entry) return "trang trước";
  if (!entry.repoId) return "danh sách repo";
  if (!entry.nodeId) return "gốc repo";
  const [file, qualname] = entry.nodeId.split("::");
  const name = qualname ?? file.split("/").pop() ?? file;
  return entry.view === "impact" ? `${name} (impact)` : name;
}

/** Nút quay lại / tiến tới node trước đó. Phím tắt: Alt+← / Alt+→ (của trình duyệt). */
export function NavButtons() {
  const navIdx = useExplorer((s) => s.navIdx);
  const trail = useExplorer((s) => s.navTrail);
  const canBack = navIdx > 0;
  const canForward = navIdx < trail.length - 1;

  // Chuột có nút back/forward (nút 3, 4) đã được trình duyệt xử lý; thêm "[" và "]" cho bàn phím.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "[") goBack();
      if (e.key === "]") goForward();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="nav-buttons">
      <button
        className="icon-btn"
        onClick={goBack}
        disabled={!canBack}
        title={canBack ? `Quay lại: ${describe(trail[navIdx - 1])}  ( [ hoặc Alt+← )` : "Không có bước trước"}
        aria-label="Quay lại"
      >
        ←
      </button>
      <button
        className="icon-btn"
        onClick={goForward}
        disabled={!canForward}
        title={canForward ? `Tiến tới: ${describe(trail[navIdx + 1])}  ( ] hoặc Alt+→ )` : "Không có bước sau"}
        aria-label="Tiến tới"
      >
        →
      </button>
    </div>
  );
}
