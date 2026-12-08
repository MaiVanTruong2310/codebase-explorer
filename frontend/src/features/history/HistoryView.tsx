import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { CommitInfo, CompareChangeKind } from "../../api/types";
import { ErrorBox, Spinner } from "../../components/common";

/**
 * Lịch sử commit: chọn hai commit của nhánh, xem hàm/class nào đổi và nơi nào gọi tới chúng
 * (backend worker/commit_compare.py, analysis/compare.py). Chỉ repo GitHub; kết quả chỉ có id
 * node, tên, đường dẫn và số dòng, không có mã nguồn. Là ước lượng tĩnh: các giới hạn backend
 * trả kèm được hiện ở cuối.
 */

const CHANGE_LABEL: Record<CompareChangeKind, string> = {
  added: "Mới",
  modified: "Đã sửa",
  removed: "Đã xoá",
};

const COUNT_LABEL: [string, string][] = [
  ["added", "thêm"],
  ["modified", "sửa"],
  ["removed", "xoá"],
  ["impacted", "bị ảnh hưởng"],
  ["impacted_tests", "bài test"],
  ["module_level_files", "file chỉ đổi ở cấp module"],
];

const label = (c: CommitInfo) =>
  `${c.sha.slice(0, 7)} · ${c.title || "(không có thông điệp)"}${c.author ? ` — ${c.author}` : ""}`;

interface Props {
  repoId: string;
  /** Độ sâu tối đa của gói. */
  maxDepth: number;
  /** Mở node (đang có ở đồ thị hiện tại) ở tab Impact. */
  onPick: (nodeId: string) => void;
}

export function HistoryView({ repoId, maxDepth, onPick }: Props) {
  const client = useQueryClient();
  const [depth, setDepth] = useState(Math.min(5, maxDepth));
  const [pickError, setPickError] = useState<string | null>(null);
  const commits = useQuery({
    queryKey: ["commits", repoId],
    queryFn: () => api.commits(repoId),
    retry: false,
    staleTime: 60_000,
  });
  const [base, setBase] = useState("");
  const [head, setHead] = useState("");
  const list = commits.data?.commits;
  // Mặc định: commit mới nhất so với commit liền trước.
  // Cũng chọn lại khi commit đã chọn không còn trong danh sách (ví dụ sau force-push), để ô
  // chọn và trạng thái không lệch nhau.
  useEffect(() => {
    if (!list || list.length < 2) return;
    const has = (sha: string) => list.some((c) => c.sha === sha);
    if (!has(head) || !has(base)) {
      setHead(list[0].sha);
      setBase(list[1].sha);
    }
  }, [list, head, base]);

  // Kết quả nằm trong cache của query (không phải state của mutation) nên vẫn còn khi người
  // dùng mở một node rồi quay lại tab này.
  const resultKey = ["compare", repoId, base, head, depth];
  const result = useQuery({
    queryKey: resultKey,
    queryFn: () => api.compareCommits(repoId, base, head, depth),
    enabled: false,
    staleTime: Infinity,
    gcTime: 30 * 60_000,
  });
  const compare = useMutation({
    mutationFn: () => api.compareCommits(repoId, base, head, depth),
    onSuccess: (res) => client.setQueryData(resultKey, res),
  });
  const busy = compare.isPending;

  // Chỉ mở node còn ở đồ thị của lần quét hiện tại; node đã xoá hoặc mới thêm sau lần quét thì
  // báo tại chỗ, không rời trang (rời đi sẽ mất màn hình kết quả và hiện lỗi 404).
  const pick = async (nodeId: string) => {
    setPickError(null);
    try {
      await api.node(repoId, nodeId);
    } catch {
      setPickError(`${nodeId} không có ở đồ thị của lần quét hiện tại (quét lại để cập nhật).`);
      return;
    }
    onPick(nodeId);
  };

  if (commits.isLoading) return <Spinner label="Đang tải danh sách commit…" />;
  if (commits.error) return <ErrorBox error={commits.error} />;
  if (!list || list.length < 2) {
    return (
      <div className="empty">
        <p>Nhánh này chưa đủ commit để so sánh.</p>
      </div>
    );
  }

  const data = result.data;
  const sub = data?.changed.filter((c) => c.kind !== "file") ?? [];
  return (
    <div className="core-view" style={{ padding: 16, overflow: "auto" }}>
      <h2 style={{ marginTop: 0 }}>Lịch sử commit</h2>
      <p className="muted small">
        Chọn hai commit để xem hàm, method, class nào đổi và nơi nào gọi tới chúng. Máy chủ tải mã
        nguồn từng commit để phân tích rồi xoá ngay, không lưu mã nguồn. Có thể mất vài chục giây.
      </p>
      <div style={{ display: "grid", gap: 8, maxWidth: 720 }}>
        <label>
          Từ (cũ hơn)
          <select value={base} disabled={busy} onChange={(e) => setBase(e.target.value)}
            style={{ width: "100%" }}>
            {list.map((c) => (
              <option key={c.sha} value={c.sha}>{label(c)}</option>
            ))}
          </select>
        </label>
        <label>
          Đến (mới hơn)
          <select value={head} disabled={busy} onChange={(e) => setHead(e.target.value)}
            style={{ width: "100%" }}>
            {list.map((c) => (
              <option key={c.sha} value={c.sha}>{label(c)}</option>
            ))}
          </select>
        </label>
        <label>
          Độ sâu tìm nơi gọi
          <select value={depth} disabled={busy} onChange={(e) => setDepth(Number(e.target.value))}
            style={{ width: "100%" }}>
            {Array.from({ length: Math.min(10, maxDepth) }, (_, i) => i + 1).map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </label>
        <div>
          <button
            type="button"
            onClick={() => compare.mutate()}
            disabled={busy || !base || !head || base === head}
          >
            {busy ? "Đang so sánh…" : "So sánh"}
          </button>
          {base === head && base !== "" && (
            <span className="muted small"> Hai commit đang trùng nhau.</span>
          )}
        </div>
      </div>

      {busy && <Spinner label="Đang tải và phân tích hai commit…" />}
      {compare.error && <ErrorBox error={compare.error} />}
      {pickError && <div className="callout callout-warn" role="status">{pickError}</div>}

      {data && (
        <>
          <p style={{ marginTop: 16 }}>
            {COUNT_LABEL.filter(([k]) => k in data.counts).map(([k, text], i) => (
              <span key={k}>
                {i > 0 && " · "}
                <strong>{data.counts[k]}</strong> {text}
              </span>
            ))}
            {data.cached && <span className="muted small"> (kết quả đã lưu tạm)</span>}
          </p>

          <h3>Hàm, method, class bị đổi ({sub.length})</h3>
          {data.changed_truncated && (
            <p className="muted small">
              Có quá nhiều node đổi; chỉ liệt kê một phần, số đếm ở trên là đầy đủ.
            </p>
          )}
          {sub.length === 0 ? (
            <p className="muted">Không có hàm hay class nào bị đổi.</p>
          ) : (
            <ul className="core-limitations-list" style={{ listStyle: "none", paddingLeft: 0 }}>
              {sub.map((c) => (
                <li key={c.node_id}>
                  <span className={`chip${c.change === "modified" ? " chip-warn" : ""}`}>
                    {CHANGE_LABEL[c.change]}
                  </span>{" "}
                  {c.change === "removed" ? (
                    <code title="Không còn ở đồ thị hiện tại">{c.node_id}</code>
                  ) : (
                    <button type="button" className="btn-link" onClick={() => void pick(c.node_id)}
                      title="Mở ở tab Impact (theo đồ thị của lần quét hiện tại)">
                      <code>{c.node_id}</code>
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}

          <h3>Nơi bị ảnh hưởng, gần nhất trước ({data.impacted.length})</h3>
          {data.impacted.length === 0 ? (
            <p className="muted">Không có nơi nào gọi tới các hàm đã sửa.</p>
          ) : (
            <ul className="core-limitations-list" style={{ listStyle: "none", paddingLeft: 0 }}>
              {data.impacted.map((i) => (
                <li key={i.node_id}>
                  <span className="muted small">{i.distance}</span>{" "}
                  <button type="button" className="btn-link" onClick={() => void pick(i.node_id)}>
                    <code>{i.node_id}</code>
                  </button>
                  {i.is_test && <span className="chip" style={{ marginLeft: 6 }}>test</span>}
                </li>
              ))}
            </ul>
          )}
          {data.truncated && (
            <p className="muted small">Danh sách bị cắt bớt (chỉ giữ phần gần nhất); thử giảm độ sâu hoặc chọn khoảng commit ngắn hơn.</p>
          )}

          <details className="callout callout-info core-limitations">
            <summary>
              <strong>Giới hạn của kết quả</strong>
            </summary>
            <ul className="core-limitations-list">
              {data.limitations.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </details>
        </>
      )}
    </div>
  );
}
