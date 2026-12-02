import type { ReactNode } from "react";
import { isPlanLimitError } from "../api/client";
import type { Confidence, NodeInfo, NodeKind } from "../api/types";
import { SnowflakeLoader } from "./ui/SnowflakeLoader";

const KIND_LABEL: Record<NodeKind, string> = {
  directory: "thư mục",
  file: "file",
  class: "class",
  function: "hàm",
  method: "method",
  mcp: "MCP",
};

/** Icon 16×16 vẽ bằng nét (currentColor), mỗi loại một hình để phân biệt cả khi không nhìn màu. */
function KindIcon({ kind, open }: { kind: NodeKind; open?: boolean }) {
  const soft = { fill: "currentColor", fillOpacity: 0.16 };
  switch (kind) {
    case "directory":
      return open ? (
        <>
          <path d="M1.5 12.5V4a1 1 0 0 1 1-1h3.3l1.5 1.5h5.2a1 1 0 0 1 1 1V7" />
          <path d="M1.5 12.5 3.3 7.5h11.2l-1.8 5z" {...soft} />
        </>
      ) : (
        <path d="M1.5 4a1 1 0 0 1 1-1h3.3l1.5 1.5h6.2a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z" {...soft} />
      );
    case "file":
      return (
        <>
          <path d="M3.5 1.5h6l3 3v10h-9z" {...soft} />
          <path d="M9.5 1.5v3h3M5.5 8h5M5.5 10.5h5" />
        </>
      );
    case "class":
      return (
        <>
          <rect x="5.5" y="1.5" width="5" height="4" rx="1" {...soft} />
          <rect x="1.5" y="10.5" width="5" height="4" rx="1" {...soft} />
          <rect x="9.5" y="10.5" width="5" height="4" rx="1" {...soft} />
          <path d="M8 5.5V8M4 10.5V8h8v2.5" />
        </>
      );
    case "function":
      return (
        <path d="M6 2.5c-1.4 0-2 .6-2 2v1.6c0 .9-.5 1.4-1.5 1.4 1 0 1.5.5 1.5 1.4v1.6c0 1.4.6 2 2 2M10 2.5c1.4 0 2 .6 2 2v1.6c0 .9.5 1.4 1.5 1.4-1 0-1.5.5-1.5 1.4v1.6c0 1.4-.6 2-2 2" />
      );
    case "mcp":
      // Cờ lê: tool, resource, prompt gọi qua giao thức MCP.
      return (
        <path
          d="M10.2 2.2a3.3 3.3 0 0 0-3.9 4.5L2.4 10.6a1.5 1.5 0 0 0 2.1 2.1l3.9-3.9a3.3 3.3 0 0 0 4.5-3.9l-2 2-1.8-.4-.4-1.8z"
          {...soft}
        />
      );
    case "method":
      return (
        <>
          <path d="M8 1.8 13.5 4.8v6.4L8 14.2 2.5 11.2V4.8z" {...soft} />
          <path d="M2.5 4.8 8 7.8l5.5-3M8 7.8v6.4" />
        </>
      );
  }
}

export function KindBadge({ kind, open }: { kind: NodeKind; open?: boolean }) {
  return (
    <span className={`kind kind-${kind}`} title={KIND_LABEL[kind]} role="img" aria-label={KIND_LABEL[kind]}>
      <svg
        viewBox="0 0 16 16"
        width="16"
        height="16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
        <KindIcon kind={kind} open={open} />
      </svg>
    </span>
  );
}

export function kindLabel(kind: NodeKind): string {
  return KIND_LABEL[kind];
}

const CONF_TITLE: Record<Confidence, string> = {
  high: "Tin cậy cao: tìm qua phạm vi, import, self/super",
  medium: "Tin cậy vừa: suy kiểu nhẹ hoặc đoán theo tên (một ứng viên)",
  low: "Tin cậy thấp: nhiều ứng viên, hoặc tên trùng method builtin",
};

/** Chấm màu theo mức tin cậy (chữ đầy đủ trong tooltip). */
export function ConfidenceDot({ value }: { value: Confidence | null }) {
  if (value === null) return null;
  return <span className={`conf-dot conf-${value}`} title={CONF_TITLE[value]} aria-label={`tin cậy ${value}`} />;
}

/** Tên hiển thị: tên trong file với class/hàm, tên file/thư mục với phần còn lại. */
export function displayName(node: Pick<NodeInfo, "qualname" | "name">): string {
  return node.qualname ?? node.name;
}

/** Node MCP ảo: "mcp:resource:server://info" -> { kind: "resource", key: "server://info" };
 *  null nếu không phải. Khóa có thể chứa "/" (URI), nên không tách như đường dẫn file. */
export function mcpParts(id: string): { kind: string; key: string } | null {
  if (!id.startsWith("mcp:")) return null;
  const rest = id.slice("mcp:".length);
  const i = rest.indexOf(":");
  return { kind: rest.slice(0, i), key: rest.slice(i + 1) };
}

/** Nhãn của node MCP: "resource: server://info"; null nếu không phải node MCP. */
export function mcpLabel(id: string): string | null {
  const parts = mcpParts(id);
  return parts && `${parts.kind}: ${parts.key}`;
}

/** "src/app/x.py::Foo.bar" -> { file: "src/app/x.py", qualname: "Foo.bar" }. */
export function splitId(id: string): { file: string; qualname: string | null } {
  const [file, qualname] = id.split("::");
  return { file, qualname: qualname ?? null };
}

export function baseName(path: string): string {
  return path.split("/").pop() ?? path;
}

export function ErrorBox({ error }: { error: unknown }) {
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="callout callout-error" role="alert">
      {message}
      {isPlanLimitError(error) ? (
        <>
          {" "}
          <a href="/pricing">Xem bảng giá</a>
        </>
      ) : null}
    </div>
  );
}

export function Spinner({ label = "Đang tải…" }: { label?: string }) {
  return (
    <div className="spinner" role="status">
      <SnowflakeLoader size={22} /> {label}
    </div>
  );
}

/** Nhóm nút chọn một giá trị (thay cho <select> với ít lựa chọn). */
export function Segmented<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: ReactNode; title?: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      <span className="segmented-label">{label}</span>
      {options.map((o) => (
        <button
          key={String(o.value)}
          role="radio"
          aria-checked={o.value === value}
          title={o.title}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const CONFIDENCE_OPTIONS: { value: Confidence; label: string; title: string }[] = [
  { value: "high", label: "Cao", title: "Chỉ cạnh tin cậy cao" },
  { value: "medium", label: "≥ Vừa", title: "Cạnh tin cậy vừa trở lên" },
  { value: "low", label: "Tất cả", title: "Mọi cạnh, kể cả tin cậy thấp" },
];
