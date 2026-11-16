import { ancestors, useExplorer } from "../state/explorer";
import { mcpLabel } from "./common";

/** Vị trí node đang chọn: thư mục > file > class > hàm. Bấm để chuyển tới cấp đó. */
export function Breadcrumb({ nodeId, repoName }: { nodeId: string; repoName: string }) {
  const select = useExplorer((s) => s.select);
  const chain = [...ancestors(nodeId), nodeId];
  return (
    <nav className="breadcrumb" aria-label="Vị trí">
      {chain.map((id, i) => {
        const last = i === chain.length - 1;
        const label =
          id === "."
            ? repoName
            : (mcpLabel(id) ?? id.split("::")[1]?.split(".").pop() ?? id.split("/").pop() ?? id);
        return (
          <span key={id} className="crumb">
            {i > 0 && <span className="crumb-sep" aria-hidden>›</span>}
            {last ? (
              <span aria-current="location">{label}</span>
            ) : (
              <button className="link" onClick={() => select(id === "." ? null : id)} title={id}>
                {label}
              </button>
            )}
          </span>
        );
      })}
    </nav>
  );
}
