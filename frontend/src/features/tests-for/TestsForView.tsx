import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { Confidence, NodeInfo } from "../../api/types";
import {
  CONFIDENCE_OPTIONS,
  ConfidenceDot,
  ErrorBox,
  KindBadge,
  Segmented,
  Spinner,
  baseName,
  displayName,
} from "../../components/common";
import { useExplorer } from "../../state/explorer";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";
import { FollowOverridesToggle } from "../impact/FollowOverridesToggle";

const CONF_LABEL: Record<Confidence, string> = {
  high: "cao (high)",
  medium: "vừa (medium)",
  low: "thấp (low)",
};

/** Danh sách bài test đi tới node đang chọn (đi ngược cạnh CALLS + USES_FIXTURE). */
export function TestsForView({ repoId, node }: { repoId: string; node: NodeInfo }) {
  const [depth, setDepth] = useState<number>(6);
  const [minConfidence, setMinConfidence] = useState<Confidence>("low");
  const select = useExplorer((s) => s.select);
  const followOverrides = useExplorer((s) => s.followOverrides);

  const { data, error, isFetching } = useQuery({
    queryKey: ["tests-for", repoId, node.id, depth, minConfidence, followOverrides],
    queryFn: () => api.testsFor(repoId, node.id, { depth, minConfidence, limit: 200, followOverrides }),
    retry: false,
  });

  const openNode = (id: string) => select(id, "graph");

  return (
    <section className="impact-pane" aria-label="Bài test của node">
      <div className="toolbar">
        <Segmented
          label="Độ sâu"
          value={depth}
          options={[1, 2, 4, 6, 10].map((d) => ({ value: d, label: String(d), title: `tối đa ${d} bước gọi` }))}
          onChange={setDepth}
        />
        <Segmented
          label="Tin cậy"
          value={minConfidence}
          options={CONFIDENCE_OPTIONS}
          onChange={setMinConfidence}
        />
        <FollowOverridesToggle />
        <span className="spacer" />
        {isFetching && <SnowflakeLoader size={18} label="Đang tải" />}
      </div>

      {error ? (
        <ErrorBox error={error} />
      ) : !data ? (
        <Spinner label="Đang tìm bài test…" />
      ) : (
        <div className="impact-body">
          <div className="stat-row">
            <div className="stat stat-strong">
              <div className="stat-value">{data.total.toLocaleString("vi-VN")}</div>
              <div className="stat-label">bài test tìm thấy</div>
            </div>
            <div className="stat">
              <div className="stat-value">{data.depth}</div>
              <div className="stat-label">bước tối đa</div>
            </div>
          </div>

          {data.truncated && (
            <p className="muted small">
              Danh sách bị cắt theo giới hạn: đang hiển thị {data.tests.length} trên tổng số {data.total} bài test.
            </p>
          )}

          {data.tests.length === 0 ? (
            <div className="callout" role="status">
              Không tìm thấy bài test nào đi tới <strong>{displayName(data.root)}</strong> trong {data.depth} bước ở
              mức tin cậy này.
              {minConfidence !== "low" && " Thử chọn “Tất cả” để bao gồm cả cạnh tin cậy thấp."}
            </div>
          ) : (
            <div className="core-card">
              <div className="core-card-head">
                <strong>Danh sách bài test ({data.tests.length})</strong>
                <span className="muted small">Bấm vào dòng để đi tới node test</span>
              </div>
              <ul className="rows" aria-label="Danh sách bài test">
                {data.tests.map((item) => (
                  <li key={item.node.id}>
                    <button
                      className="row"
                      onClick={() => openNode(item.node.id)}
                      title={`${item.node.id} · khoảng cách ${item.distance} bước · tin cậy ${item.confidence}`}
                    >
                      <ConfidenceDot value={item.confidence} />
                      <KindBadge kind={item.node.kind} />
                      <span className="row-name">{displayName(item.node)}</span>
                      <span className="tag tag-test">test</span>
                      <span className="row-file">{baseName(item.node.path)}</span>
                      <span className="chip mono">
                        {item.distance === 0 ? "0 bước (chính là test)" : `${item.distance} bước`}
                      </span>
                      <span className="chip mono">tin cậy: {CONF_LABEL[item.confidence]}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {data.limitations.length > 0 && (
            <div className="callout callout-info core-limitations" aria-label="Giới hạn nhận diện bài test">
              <strong>Giới hạn của kết quả (limitations):</strong>
              <ul className="core-limitations-list">
                {data.limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
