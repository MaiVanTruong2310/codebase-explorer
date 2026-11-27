import { useEffect } from "react";
import { create } from "zustand";
import type { Repo } from "../../api/types";
import { SnowflakeGrow } from "./SnowflakeGrow";

/**
 * Khoảnh khắc "quét xong": bông tuyết nở ra một lần kèm số node và cạnh của repo vừa quét.
 * Gọi `showScanBloom(repo)` sau khi quét thành công; <ScanBloomViewport/> gắn ở gốc App.
 * Tự ẩn sau vài giây; bấm vào để đóng sớm. Không dùng cho lỗi (lỗi vẫn hiện ở ErrorBox).
 */

interface BloomInfo {
  key: number;
  name: string;
  nodes: number;
  edges: number;
}

interface BloomState {
  bloom: BloomInfo | null;
  show: (info: Omit<BloomInfo, "key">) => void;
  hide: () => void;
}

const useBloomStore = create<BloomState>((set) => ({
  bloom: null,
  show: (info) => set({ bloom: { ...info, key: Date.now() } }),
  hide: () => set({ bloom: null }),
}));

/** Hiện hiệu ứng quét xong cho một repo đã sẵn sàng (bỏ qua nếu chưa có số liệu). */
export function showScanBloom(repo: Repo): void {
  if (repo.status !== "ready" || !repo.stats) return;
  const { nodes, edges } = repo.stats;
  // Đếm như thanh trên của Explorer: hàm + method, và chỉ cạnh gọi (không tính import, kế thừa).
  const callEdges = CALL_EDGE_KINDS.reduce((acc, k) => acc + (edges[k] ?? 0), 0);
  useBloomStore.getState().show({
    name: repo.name,
    nodes: (nodes.function ?? 0) + (nodes.method ?? 0),
    edges: callEdges,
  });
}

/** Cạnh gọi (CALL_KINDS trong backend/analysis/graph.py). */
const CALL_EDGE_KINDS = ["CALLS", "MCP_CALLS", "DISPATCHES", "USES_FIXTURE"] as const;

const VISIBLE_MS = 3200;
const fmt = new Intl.NumberFormat("vi-VN");

export function ScanBloomViewport() {
  const bloom = useBloomStore((s) => s.bloom);
  const hide = useBloomStore((s) => s.hide);

  useEffect(() => {
    if (!bloom) return;
    const timer = window.setTimeout(hide, VISIBLE_MS);
    return () => window.clearTimeout(timer);
  }, [bloom, hide]);

  if (!bloom) return null;
  return (
    <div className="ce-bloom" role="status" aria-live="polite" key={bloom.key}>
      <button type="button" className="ce-bloom-card" onClick={hide} title="Đóng">
        <SnowflakeGrow className="ce-bloom-flake" />
        <span className="ce-bloom-text">
          <strong>Quét xong {bloom.name}</strong>
          <span>
            {fmt.format(bloom.nodes)} hàm · {fmt.format(bloom.edges)} cạnh gọi
          </span>
        </span>
      </button>
    </div>
  );
}
