import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { Confidence, EdgeKind, NodeInfo, Repo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
  displayName,
  kindLabel,
} from "../../components/common";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";
import { decoratorLabel } from "../../api/decorators";
import { filesByLanguage } from "../../api/languages";
import { LanguageBar } from "../../components/ui/LanguageBar";

/** Trang/tab tổng quan cấp repo: kiến trúc (số liệu, điểm nóng, vòng import) & ứng viên code chết. */
/**
 * Ý nghĩa từng loại cạnh, khớp `analysis/graph.py`. `call`: thuộc CALL_KINDS (impact, tests-for,
 * trace đi theo). OVERRIDES không phải lời gọi nhưng impact, tests-for, trace vẫn đi qua khi bật
 * "Qua ghi đè".
 */
const EDGE_KIND_INFO: { kind: EdgeKind; call: boolean; text: string }[] = [
  { kind: "CALLS", call: true, text: "Hàm gọi hàm." },
  { kind: "USES_FIXTURE", call: true, text: "Test hoặc fixture dùng fixture (pytest, TestMain, suite testify…)." },
  { kind: "MCP_CALLS", call: true, text: "Nơi gọi call_tool / read_resource tới node MCP ảo." },
  { kind: "DISPATCHES", call: true, text: "Node MCP ảo tới hàm đăng ký với server MCP." },
  { kind: "OVERRIDES", call: false, text: "Method ghi đè hoặc cài đặt method của lớp cha, interface." },
  { kind: "INHERITS", call: false, text: "Class kế thừa class hoặc interface trong repo." },
  { kind: "REFERENCES", call: false, text: "Hàm được truyền như giá trị (callback), không phải lời gọi." },
  { kind: "IMPORTS", call: false, text: "File import file." },
];

export function RepoOverviewView({ repoId, repo }: { repoId: string; repo?: Repo }) {
  const [minConfidence, setMinConfidence] = useState<Confidence>("medium");
  const select = useExplorer((s) => s.select);

  const arch = useQuery({
    queryKey: ["architecture", repoId, minConfidence],
    queryFn: () => api.architecture(repoId, { minConfidence, limit: 20 }),
    retry: false,
  });

  const dead = useQuery({
    queryKey: ["dead-code", repoId],
    queryFn: () => api.deadCode(repoId, { limit: 200 }),
    retry: false,
  });

  const openNode = (id: string) => select(id, "graph");
  const openFile = (id: string) => select(id, "neighbors");

  const shortSha = repo?.commit_sha ? repo.commit_sha.slice(0, 7) : null;

  return (
    <section className="impact-pane" aria-label="Tổng quan kiến trúc và code chết của repo">
      <div className="toolbar">
        <Segmented
          label="Tin cậy kiến trúc"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={setMinConfidence}
        />
        {repo && (
          <div className="chips" aria-label="Thông tin lần quét">
            {shortSha && (
              <span className="chip mono" title={`Commit SHA: ${repo.commit_sha}`}>
                commit: {shortSha}
              </span>
            )}
            {repo.scanned_at && (
              <span className="chip">
                Quét lúc: {new Date(repo.scanned_at).toLocaleString("vi-VN")}
              </span>
            )}
            {repo.pipeline_version && (
              <span className="chip mono">pipeline: {repo.pipeline_version}</span>
            )}
          </div>
        )}
        <span className="spacer" />
        {(arch.isFetching || dead.isFetching) && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>

      <div className="impact-body">
        {/* --- Phần 1: Architecture --- */}
        <div className="core-section-block" aria-label="Kiến trúc repo">
          <div className="core-section-title">
            <h2>Kiến trúc & Điểm nóng (Architecture)</h2>
            <span className="muted small">
              Thống kê cấu trúc, điểm vào framework, hàm fan-in cao và vòng phụ thuộc import giữa các file.
            </span>
          </div>

          {repo?.stats && <LanguageBar languages={filesByLanguage(repo.stats)} />}

          {arch.error ? (
            <ErrorBox error={arch.error} />
          ) : !arch.data ? (
            <Spinner label="Đang tải tổng quan kiến trúc…" />
          ) : (
            <>
              <div className="stat-row">
                <div className="stat stat-strong">
                  <div className="stat-value">{(arch.data.node_counts.file ?? 0).toLocaleString("vi-VN")}</div>
                  <div className="stat-label">file nguồn</div>
                </div>
                <div className="stat">
                  <div className="stat-value">{(arch.data.node_counts.class ?? 0).toLocaleString("vi-VN")}</div>
                  <div className="stat-label">class</div>
                </div>
                <div className="stat">
                  <div className="stat-value">
                    {((arch.data.node_counts.function ?? 0) + (arch.data.node_counts.method ?? 0)).toLocaleString(
                      "vi-VN",
                    )}
                  </div>
                  <div className="stat-label">hàm & method</div>
                </div>
                <div className="stat">
                  <div className="stat-value">{arch.data.tests_total.toLocaleString("vi-VN")}</div>
                  <div className="stat-label">bài test</div>
                </div>
                <div className="stat">
                  <div className="stat-value">{(arch.data.edge_counts.CALLS ?? 0).toLocaleString("vi-VN")}</div>
                  <div className="stat-label">cạnh CALLS</div>
                </div>
                <div className="stat">
                  <div className="stat-value">{arch.data.import_cycles_total.toLocaleString("vi-VN")}</div>
                  <div className="stat-label">vòng import</div>
                </div>
              </div>

              <div className="impact-entries-bar" aria-label="Số cạnh theo loại">
                <span className="muted small">Cạnh theo loại:</span>
                <div className="chips">
                  {EDGE_KIND_INFO.map((k) => (
                    <span
                      key={k.kind}
                      className={`chip mono${k.call ? "" : " chip-muted"}`}
                      title={`${k.text}${k.call ? " Là cạnh gọi: impact, tests-for, trace đi theo." : ""}`}
                    >
                      {k.kind}: <strong>{(arch.data.edge_counts[k.kind] ?? 0).toLocaleString("vi-VN")}</strong>
                    </span>
                  ))}
                </div>
              </div>

              <div className="impact-entries-bar" aria-label="Điểm vào của repo theo decorator">
                <span className="muted small">Điểm vào theo decorator (entries):</span>
                {Object.keys(arch.data.entries).length === 0 ? (
                  <span className="muted small ce-empty-flake">Không có hàm điểm vào decorator nào.</span>
                ) : (
                  <div className="chips">
                    {Object.entries(arch.data.entries).map(([dec, count]) => (
                      <span key={dec} className="chip chip-entry mono">
                        {decoratorLabel(dec)}: <strong>{count}</strong>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="core-two-col">
                <div className="core-card">
                  <div className="core-card-head">
                    <div>
                      <strong>
                        Điểm nóng (Hotspots) <span className="count">{arch.data.hotspots.length}</span>
                      </strong>
                      <div className="muted small">Các hàm/method được nhiều nơi gọi vào nhất (fan-in cao)</div>
                    </div>
                  </div>
                  {arch.data.hotspots.length === 0 ? (
                    <p className="muted small pad ce-empty-flake">Chưa có điểm nóng nào ở mức tin cậy này.</p>
                  ) : (
                    <ul className="rows" aria-label="Danh sách điểm nóng">
                      {arch.data.hotspots.map((h) => (
                        <li key={h.node.id}>
                          <button
                            type="button"
                            className="row"
                            onClick={() => openNode(h.node.id)}
                            title={h.node.id}
                          >
                            <KindBadge kind={h.node.kind} />
                            <span className="row-name">{displayName(h.node)}</span>
                            <span className="row-file">{baseName(h.node.path)}</span>
                            <span className="chip mono" title="Số nơi gọi vào (fan-in)">
                              fan-in: {h.fan_in}
                            </span>
                            <span className="chip mono" title="Số hàm gọi ra (fan-out)">
                              fan-out: {h.fan_out}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="core-card">
                  <div className="core-card-head">
                    <div>
                      <strong>
                        Vòng import (Import cycles){" "}
                        <span className="count">{arch.data.import_cycles_total}</span>
                      </strong>
                      <div className="muted small">Các nhóm file import vòng tròn lẫn nhau</div>
                    </div>
                  </div>
                  {arch.data.import_cycles.length === 0 ? (
                    <p className="muted small pad ce-empty-flake">Không phát hiện vòng import giữa các file.</p>
                  ) : (
                    <ul className="core-cycle-list" aria-label="Danh sách vòng import">
                      {arch.data.import_cycles.map((cycle, idx) => (
                        <li key={idx} className="core-cycle-item">
                          <span className="chip mono">Vòng #{idx + 1}</span>
                          <div className="core-cycle-chain">
                            {cycle.map((filePath, fIdx) => (
                              <span key={`${filePath}-${fIdx}`} className="core-cycle-node">
                                <button
                                  type="button"
                                  className="link mono"
                                  onClick={() => openFile(filePath)}
                                  title={`Mở phụ thuộc của file ${filePath}`}
                                >
                                  {filePath}
                                </button>
                                {fIdx < cycle.length - 1 && <span className="muted"> → </span>}
                              </span>
                            ))}
                            {cycle.length > 1 && (
                              <span className="muted mono"> → {cycle[0]}</span>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </>
          )}
        </div>

        {/* --- Phần 2: Dead Code (Ứng viên để xem lại + limitations hiển thị ngay cạnh) --- */}
        <div className="core-section-block" aria-label="Ứng viên code chết">
          <div className="core-section-title">
            <h2>Code chết — Ứng viên để xem lại (Dead Code Candidates)</h2>
            <span className="muted small">
              Danh sách này chỉ là <strong>ứng viên để xem lại</strong>, không phải kết luận chắc chắn hàm không được
              dùng. Xem kỹ các giới hạn phân tích tĩnh ngay bên cạnh.
            </span>
          </div>

          {dead.error ? (
            <ErrorBox error={dead.error} />
          ) : !dead.data ? (
            <Spinner label="Đang tải danh sách ứng viên code chết…" />
          ) : (
            <div className="core-deadcode-grid">
              <div className="core-card">
                <div className="core-card-head">
                  <div>
                    <strong>
                      Ứng viên để xem lại <span className="count">{dead.data.total}</span>
                    </strong>
                    <div className="muted small">
                      Các hàm/method không thấy cạnh gọi vào tĩnh và không có decorator điểm vào đã biết
                      {dead.data.truncated && ` (đang hiện ${dead.data.candidates.length}/${dead.data.total})`}
                    </div>
                  </div>
                </div>
                {dead.data.candidates.length === 0 ? (
                  <p className="muted small pad">
                    Không có ứng viên code chết nào trong repo này.
                  </p>
                ) : (
                  <ul className="rows" aria-label="Danh sách ứng viên để xem lại">
                    {dead.data.candidates.map((cand: NodeInfo) => (
                      <li key={cand.id}>
                        <button
                          type="button"
                          className="row"
                          onClick={() => openNode(cand.id)}
                          title={cand.id}
                        >
                          <KindBadge kind={cand.kind} />
                          <span className="row-name">{displayName(cand)}</span>
                          <span className="tag">{kindLabel(cand.kind)}</span>
                          <span className="row-file mono">
                            {cand.path}
                            {cand.line !== null ? `:${cand.line}` : ""}
                          </span>
                          <span className="chip chip-warn">ứng viên để xem lại</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <aside className="core-card core-limitations-aside" aria-label="Giới hạn phân tích code chết">
                <div className="core-card-head">
                  <div>
                    <strong>Giới hạn của kết quả (limitations)</strong>
                    <div className="muted small">
                      Hiển thị trực tiếp cạnh danh sách ứng viên để đối chiếu trước khi xóa code
                    </div>
                  </div>
                </div>
                <ul className="core-limitations-list">
                  {dead.data.limitations.map((lim, idx) => (
                    <li key={idx}>{lim}</li>
                  ))}
                </ul>
              </aside>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
