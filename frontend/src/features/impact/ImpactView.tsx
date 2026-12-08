import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { NodeInfo, RefInfo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
  displayName,
} from "../../components/common";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";
import { decoratorLabel } from "../../api/decorators";
import { FollowOverridesToggle } from "./FollowOverridesToggle";
import { QueryLimitations } from "./QueryLimitations";

const LIMIT = 500;

/** Sửa node thì những hàm nào có thể bị ảnh hưởng (đi ngược cạnh CALLS). */
export function ImpactView({ repoId, node }: { repoId: string; node: NodeInfo }) {
  const depth = useExplorer((s) => s.impactDepth);
  const minConfidence = useExplorer((s) => s.impactMinConfidence);
  const setImpact = useExplorer((s) => s.setImpact);
  const followOverrides = useExplorer((s) => s.followOverrides);
  const select = useExplorer((s) => s.select);

  const { data, error, isFetching } = useQuery({
    queryKey: ["impact", repoId, node.id, depth, minConfidence, followOverrides],
    queryFn: () => api.impact(repoId, node.id, { depth, minConfidence, limit: LIMIT, followOverrides }),
    placeholderData: (prev) => prev,
  });

  const open = (id: string) => select(id, "graph");

  const byDistance = new Map<number, NodeInfo[]>();
  for (const item of data?.affected ?? []) {
    const list = byDistance.get(item.distance) ?? [];
    list.push(item.node);
    byDistance.set(item.distance, list);
  }
  const files = new Set((data?.affected ?? []).map((i) => i.node.path));
  const affectedEntries = Object.entries(data?.affected_entries ?? {});
  const affectedEntriesTotal = affectedEntries.reduce((sum, [, c]) => sum + c, 0);

  return (
    <section className="impact-pane" aria-label="Impact">
      <div className="toolbar">
        <Segmented
          label="Độ sâu"
          value={depth}
          options={[1, 2, 3, 5, 10].map((d) => ({ value: d, label: String(d), title: `tối đa ${d} bước gọi` }))}
          onChange={(d) => setImpact({ impactDepth: d })}
        />
        <Segmented
          label="Tin cậy"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={(v) => setImpact({ impactMinConfidence: v })}
        />
        <FollowOverridesToggle />
        <span className="spacer" />
        {isFetching && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>
      {error ? (
        <ErrorBox error={error} />
      ) : !data ? (
        <Spinner />
      ) : (
        <div className="impact-body">
          <div className="stat-row">
            <Stat value={data.affected_total} label="node bị ảnh hưởng" strong />
            <Stat value={data.affected_tests_total ?? 0} label="bài test bị ảnh hưởng" />
            <Stat value={affectedEntriesTotal} label="điểm vào (entry)" />
            <Stat value={files.size} label="file" />
            <Stat value={data.changed_count} label={data.changed_count > 1 ? "node trong vùng sửa" : "node được sửa"} />
            <Stat value={data.possible_refs_total} label="lời gọi mơ hồ" />
          </div>
          <div className="impact-entries-bar" aria-label="Điểm vào theo decorator">
            <span className="muted small">Điểm vào bị ảnh hưởng theo decorator:</span>
            {affectedEntries.length === 0 ? (
              <span className="muted small ce-empty-flake">Không có decorator điểm vào nào trong vùng ảnh hưởng.</span>
            ) : (
              <div className="chips">
                {affectedEntries.map(([decorator, count]) => (
                  <span key={decorator} className="chip chip-entry mono">
                    {decoratorLabel(decorator)}: <strong>{count}</strong>
                  </span>
                ))}
              </div>
            )}
          </div>
          <p className="muted small">
            Ước lượng tĩnh: đi ngược cạnh gọi hàm tối đa {depth} bước, mức tin cậy từ{" "}
            {CONFIDENCE_OPTIONS.find((o) => o.value === minConfidence)?.label.toLowerCase()}. Thiếu lời gọi động,
            callback và lời gọi qua thư viện; mức tin cậy chưa được kiểm chứng bằng nhãn.
            {data.truncated && ` Chỉ hiện ${data.affected.length} node gần nhất.`}
          </p>

          {data.affected_total === 0 && (
            <div className="callout">
              Không thấy hàm nào gọi tới {displayName(data.root)} ở mức tin cậy này.
              {minConfidence !== "low" && " Thử chọn “Tất cả” để xem cả cạnh tin cậy thấp."}
            </div>
          )}

          <ol className="impact-steps">
            {[...byDistance.entries()].map(([distance, nodes]) => (
              <li key={distance} className="impact-step">
                <div className="step-mark">
                  <span className="step-num">{distance}</span>
                  <span className="muted small">bước</span>
                </div>
                <div className="step-body">
                  <div className="step-title">
                    {distance === 1 ? "Gọi trực tiếp" : `Gián tiếp qua ${distance - 1} hàm`}{" "}
                    <span className="count">{nodes.length}</span>
                  </div>
                  <ul className="rows">
                    {nodes.map((n) => (
                      <li key={n.id}>
                        <button className="row" onClick={() => open(n.id)} title={n.id}>
                          <KindBadge kind={n.kind} />
                          <span className="row-name">{displayName(n)}</span>
                          {n.is_test && <span className="tag tag-test">test</span>}
                          {n.entry_decorator && <span className="tag tag-entry mono">{decoratorLabel(n.entry_decorator)}</span>}
                          <span className="row-file">{baseName(n.path)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              </li>
            ))}
          </ol>

          {data.possible_refs_total > 0 && (
            <details className="section">
              <summary>
                Lời gọi mơ hồ có thể gọi vào đây <span className="count">{data.possible_refs_total}</span>
              </summary>
              <div className="section-body">
                <p className="muted small">
                  Không vẽ thành cạnh vì có quá nhiều hàm cùng tên. Cần xem code để biết có thật sự gọi tới không.
                </p>
                <RefList refs={data.possible_refs} onOpen={open} />
              </div>
            </details>
          )}

          <QueryLimitations />
        </div>
      )}
    </section>
  );
}

function Stat({ value, label, strong }: { value: number; label: string; strong?: boolean }) {
  return (
    <div className={`stat${strong ? " stat-strong" : ""}`}>
      <div className="stat-value">{value.toLocaleString("vi-VN")}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

export function RefList({ refs, onOpen }: { refs: RefInfo[]; onOpen: (id: string) => void }) {
  return (
    <ul className="rows">
      {refs.map((r, i) => (
        // Cùng một dòng có thể có hai lời gọi trùng tên (a.get() và b.get()).
        <li key={`${r.source}:${r.line}:${r.name}:${i}`}>
          <button className="row" onClick={() => onOpen(r.source)} title={r.source}>
            <span className="row-name">
              <code>.{r.name}()</code>
            </span>
            <span className="row-file">
              {r.source.split("::")[1] ?? baseName(r.source)} · khớp {r.candidates.length} hàm
            </span>
            <span className="row-lines">L{r.line}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
