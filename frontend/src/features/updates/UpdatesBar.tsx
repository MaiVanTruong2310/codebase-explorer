import { useQuery } from "@tanstack/react-query";
import { type CSSProperties, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { Repo, ScanChange, ScanChangeKind } from "../../api/types";

/**
 * Bản mới và thay đổi giữa hai lần quét (backend worker/upstream.py, worker/scan_changes.py):
 *
 * - Nguồn có commit mới hơn đồ thị: báo "Có bản mới" và nút Cập nhật (người được quét lại).
 * - Sau một lần quét lại: số node thêm, sửa, xoá; mở danh sách để chọn node.
 *
 * Nhãn chỉ nói node nào thêm, sửa, xoá; không nói đó là sửa lỗi hay tính năng mới.
 */

export const CHANGE_LABEL: Record<ScanChangeKind, string> = {
  added: "Mới",
  modified: "Đã sửa",
  removed: "Đã xoá",
};

const short = (sha: string | null | undefined) => (sha ? sha.slice(0, 7) : "?");

const LINK_STYLE: CSSProperties = {
  background: "none",
  border: "none",
  padding: 0,
  cursor: "pointer",
  textDecoration: "underline",
  color: "inherit",
};

/** Map node id -> loại thay đổi ở lần quét gần nhất, dùng chung cho cây và danh sách. */
export function useScanChanges(repoId: string, enabled = true) {
  return useQuery({
    queryKey: ["scan-changes", repoId],
    queryFn: () => api.scanChanges(repoId),
    enabled,
    staleTime: 60_000,
  });
}

export function useChangeMap(repoId: string): Map<string, ScanChangeKind> {
  const { data } = useScanChanges(repoId);
  return useMemo(() => {
    const map = new Map<string, ScanChangeKind>();
    for (const item of data?.items ?? []) map.set(item.node_id, item.change);
    return map;
  }, [data]);
}

export function ChangeChip({ change }: { change: ScanChangeKind }) {
  return (
    <span
      className={`chip${change === "modified" ? " chip-warn" : ""}`}
      title={`${CHANGE_LABEL[change]} so với lần quét trước`}
      style={{ marginLeft: 6, fontSize: 11, padding: "0 6px" }}
    >
      {CHANGE_LABEL[change]}
    </span>
  );
}

interface Props {
  repoId: string;
  repo: Repo | undefined;
  canRescan: boolean;
  rescanning: boolean;
  onRescan: () => void;
  onPick: (nodeId: string) => void;
}

export function UpdatesBar({ repoId, repo, canRescan, rescanning, onRescan, onPick }: Props) {
  const [open, setOpen] = useState(false);
  // Người dùng đã đóng thông báo thay đổi của lần quét nào (theo commit đích), nhớ theo trình
  // duyệt. Quét lại ra commit khác thì thông báo hiện lại.
  const dismissKey = `ce.dismissed-scan.${repoId}`;
  const [dismissed, setDismissed] = useState<string | null>(() => {
    try {
      return window.localStorage.getItem(dismissKey);
    } catch {
      return null;
    }
  });
  const updates = useQuery({
    queryKey: ["repo-updates", repoId],
    queryFn: () => api.repoUpdates(repoId),
    enabled: repo?.status !== "scanning",
    staleTime: 60_000,
    retry: false,
  });
  const summary = repo?.changes_summary ?? null;
  const changes = useScanChanges(repoId, open);
  const scanKey = `${summary?.from_commit ?? ""}>${summary?.to_commit ?? ""}`;
  const counts =
    summary && !summary.baseline && dismissed !== scanKey ? summary.counts : null;

  function dismissScan() {
    setOpen(false);
    setDismissed(scanKey);
    try {
      window.localStorage.setItem(dismissKey, scanKey);
    } catch {
      // Không ghi được thì chỉ đóng trong phiên này.
    }
  }
  const changed = counts ? counts.added + counts.modified + counts.removed : 0;
  const hasUpdate = updates.data?.has_update === true;

  if (!hasUpdate && !counts) return null;

  return (
    <div className="callout callout-info" role="status">
      {hasUpdate ? (
        <div>
          <strong>Có bản mới</strong>: nguồn đang ở commit{" "}
          <code>{short(updates.data?.latest_commit)}</code>, đồ thị dựng từ{" "}
          <code>{short(updates.data?.current_commit)}</code>.{" "}
          {canRescan ? (
            <button type="button" onClick={onRescan} disabled={rescanning}>
              {rescanning ? "Đang cập nhật…" : "Cập nhật"}
            </button>
          ) : (
            <span className="muted">Nhờ developer hoặc admin cập nhật.</span>
          )}
        </div>
      ) : null}
      {counts ? (
        <div>
          Lần quét gần nhất ({short(summary?.from_commit)} → {short(summary?.to_commit)}):{" "}
          {changed === 0 ? (
            "không có hàm, class hay file nào thay đổi."
          ) : (
            <>
              {counts.added} mới
              {summary?.modified_known ? `, ${counts.modified} đã sửa` : ""}, {counts.removed} đã xoá.{" "}
              <button type="button" onClick={() => setOpen(!open)}>
                {open ? "Ẩn danh sách" : "Xem danh sách"}
              </button>
            </>
          )}{" "}
          <button type="button" onClick={dismissScan} aria-label="Đóng thông báo lần quét">
            Đóng
          </button>
        </div>
      ) : null}
      {open && changes.data ? (
        <div style={{ marginTop: 8 }}>
          {changes.data.limitations.length > 0 ? (
            <ul className="muted" style={{ margin: "0 0 8px", paddingLeft: 18 }}>
              {changes.data.limitations.map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          ) : null}
          <ul style={{ maxHeight: 240, overflow: "auto", margin: 0, paddingLeft: 0, listStyle: "none" }}>
            {changes.data.items.map((item: ScanChange) => (
              <li key={item.node_id}>
                <ChangeChip change={item.change} />{" "}
                {item.change === "removed" ? (
                  <span className="mono" title={item.node_id}>
                    {item.node_id}
                  </span>
                ) : (
                  <button
                    type="button"
                    className="mono"
                    style={LINK_STYLE}
                    title={item.node_id}
                    onClick={() => onPick(item.node_id)}
                  >
                    {item.node_id}
                  </button>
                )}
              </li>
            ))}
          </ul>
          {changes.data.total > changes.data.items.length ? (
            <p className="muted">
              Hiện {changes.data.items.length} / {changes.data.total} thay đổi.
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
