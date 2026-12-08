import type { LanguageCount } from "../../api/languages";

/** Chấm màu của một ngôn ngữ. */
export function LanguageDot({ color, title }: { color: string; title?: string }) {
  return <i className="lang-dot" style={{ background: color }} title={title} aria-hidden={!title} />;
}

/**
 * Thanh tỉ lệ số file theo ngôn ngữ, kèm chú thích tên và số file. Chỉ vẽ khi có ít nhất một
 * ngôn ngữ; repo một ngôn ngữ vẫn có thanh để người xem biết repo được quét bằng ngôn ngữ nào.
 */
export function LanguageBar({ languages }: { languages: LanguageCount[] }) {
  const total = languages.reduce((sum, l) => sum + l.count, 0);
  if (total === 0) return null;
  return (
    <div className="lang-bar-wrap" aria-label="Số file theo ngôn ngữ">
      <div className="lang-bar" aria-hidden>
        {languages.map((l) => (
          <span key={l.key} style={{ width: `${(l.count / total) * 100}%`, background: l.color }} />
        ))}
      </div>
      <div className="lang-legend">
        {languages.map((l) => (
          <span key={l.key} className="small">
            <LanguageDot color={l.color} /> {l.name}{" "}
            <span className="muted">
              {l.count.toLocaleString("vi-VN")} file ({Math.round((l.count / total) * 1000) / 10}%)
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
