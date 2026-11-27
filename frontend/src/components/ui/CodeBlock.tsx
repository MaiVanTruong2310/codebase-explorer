import { useEffect, useState } from "react";
import { CheckIcon, CopyIcon } from "./Icons";

export interface CodeBlockProps {
  code: string;
  language?: string;
  filename?: string;
  showLineNumbers?: boolean;
  maxHeight?: string;
  className?: string;
}

function fallbackCopy(text: string): boolean {
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    textarea.style.pointerEvents = "none";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

/** Khối hiển thị mã nguồn / cấu hình MCP kèm nút sao chép 1-click và fallback an toàn. */
export function CodeBlock({
  code,
  language = "text",
  filename,
  showLineNumbers = false,
  maxHeight,
  className = "",
}: CodeBlockProps) {
  const [status, setStatus] = useState<"idle" | "copied" | "error">("idle");

  useEffect(() => {
    if (status === "idle") return;
    const timer = window.setTimeout(() => setStatus("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [status]);

  async function handleCopy() {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(code);
        setStatus("copied");
        return;
      }
    } catch {
      // Thử fallback execCommand bên dưới nếu Clipboard API bị từ chối
    }

    if (fallbackCopy(code)) {
      setStatus("copied");
    } else {
      setStatus("error");
    }
  }

  const lines = code.split("\n");
  const headerLabel = filename ? `${filename} (${language})` : language;

  return (
    <div className={`ce-code-block ${className}`.trim()}>
      <div className="ce-code-header">
        <span className="ce-code-lang">{headerLabel}</span>
        <button
          type="button"
          className="ce-code-copy"
          aria-label="Sao chép mã"
          onClick={handleCopy}
        >
          {status === "copied" ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
          <span>
            {status === "copied"
              ? "Đã sao chép"
              : status === "error"
                ? "Không thể sao chép"
                : "Sao chép"}
          </span>
        </button>
      </div>

      <span className="sr-only" aria-live="polite">
        {status === "copied"
          ? "Đã sao chép nội dung vào khay nhớ tạm."
          : status === "error"
            ? "Không thể sao chép tự động."
            : ""}
      </span>

      <pre className="ce-code-pre" style={maxHeight ? { maxHeight } : undefined}>
        <code>
          {showLineNumbers
            ? lines.map((line, idx) => (
                <div key={idx}>
                  <span className="ce-code-line-num" aria-hidden="true">
                    {idx + 1}
                  </span>
                  <span>{line}</span>
                </div>
              ))
            : code}
        </code>
      </pre>
    </div>
  );
}
