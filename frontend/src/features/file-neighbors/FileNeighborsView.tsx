import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { Confidence, FileNeighbor, NodeInfo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
} from "../../components/common";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

/** Hai danh sách file lân cận: phụ thuộc vào (outgoing) và được phụ thuộc bởi (incoming). */
export function FileNeighborsView({ repoId, node }: { repoId: string; node: NodeInfo }) {
  const [minConfidence, setMinConfidence] = useState<Confidence>("low");
  const select = useExplorer((s) => s.select);

  const { data, error, isFetching } = useQuery({
    queryKey: ["file-neighbors", repoId, node.id, minConfidence],
    queryFn: () => api.fileNeighbors(repoId, node.id, { minConfidence }),
    retry: false,
  });

  const openFile = (fileId: string) => select(fileId, "neighbors");

  return (
    <section className="impact-pane" aria-label="Phụ thuộc giữa các file">
      <div className="toolbar">
        <Segmented
          label="Tin cậy"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={setMinConfidence}
        />
        <span className="spacer" />
        {isFetching && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>

      {error ? (
        <div>
          <ErrorBox error={error} />
          {node.kind !== "file" && node.path && (
            <div className="callout callout-info">
              Node đang chọn là <code>{node.kind}</code>.{" "}
              <button className="btn-soft" onClick={() => select(node.path, "neighbors")}>
                Xem phụ thuộc của file {node.path} →
              </button>
            </div>
          )}
        </div>
      ) : !data ? (
        <Spinner label="Đang tải phụ thuộc file…" />
      ) : (
        <div className="impact-body">
          <div className="stat-row">
            <div className="stat stat-strong">
              <div className="stat-value">{data.outgoing.length.toLocaleString("vi-VN")}</div>
              <div className="stat-label">file phụ thuộc vào (outgoing)</div>
            </div>
            <div className="stat stat-strong">
              <div className="stat-value">{data.incoming.length.toLocaleString("vi-VN")}</div>
              <div className="stat-label">file được phụ thuộc bởi (incoming)</div>
            </div>
          </div>

          <div className="core-two-col">
            <NeighborGroup
              title="Phụ thuộc vào (outgoing)"
              subtitle={`Các file mà ${baseName(data.file.path)} gọi tới hoặc import`}
              items={data.outgoing}
              emptyText="File này không phụ thuộc vào file nào khác trong repo ở mức tin cậy đã chọn."
              onSelect={openFile}
            />
            <NeighborGroup
              title="Được phụ thuộc bởi (incoming)"
              subtitle={`Các file gọi vào hoặc import ${baseName(data.file.path)}`}
              items={data.incoming}
              emptyText="Không có file nào trong repo phụ thuộc vào file này ở mức tin cậy đã chọn."
              onSelect={openFile}
            />
          </div>
        </div>
      )}
    </section>
  );
}

function NeighborGroup({
  title,
  subtitle,
  items,
  emptyText,
  onSelect,
}: {
  title: string;
  subtitle: string;
  items: FileNeighbor[];
  emptyText: string;
  onSelect: (fileId: string) => void;
}) {
  return (
    <div className="core-card">
      <div className="core-card-head">
        <div>
          <strong>
            {title} <span className="count">{items.length}</span>
          </strong>
          <div className="muted small">{subtitle}</div>
        </div>
      </div>
      {items.length === 0 ? (
        <p className="muted small pad">{emptyText}</p>
      ) : (
        <ul className="rows" aria-label={title}>
          {items.map((item) => (
            <li key={item.file.id}>
              <button
                className="row"
                onClick={() => onSelect(item.file.id)}
                title={item.file.path}
              >
                <KindBadge kind={item.file.kind} />
                <span className="row-name">{baseName(item.file.path)}</span>
                <span className="row-file mono">{item.file.path}</span>
                {item.imports && (
                  <span className="tag tag-import" title="Có cạnh IMPORTS trực tiếp">
                    import
                  </span>
                )}
                {item.via_mcp && (
                  <span className="tag tag-mcp" title="Đi qua giao thức MCP">
                    qua MCP
                  </span>
                )}
                <span className="chip mono" title="Tổng số cạnh nối giữa hai file">
                  {item.edge_count} cạnh
                </span>
                <span className="chip mono" title="Tổng số dòng gọi hàm (call sites)">
                  {item.call_site_count} chỗ gọi
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
