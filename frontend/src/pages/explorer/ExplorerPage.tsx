import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type CSSProperties, useEffect } from "react";
import { api } from "../../api/client";
import { Breadcrumb } from "../../components/Breadcrumb";
import { ErrorBox, Spinner } from "../../components/common";
import { CollapsedRail, Resizer, usePaneOpen, usePaneWidth } from "../../components/Resizer";
import { SearchBox } from "../../components/SearchBox";
import { TopBar } from "../../components/TopBar";
import { NodePanel } from "../../features/function-panel/NodePanel";
import { GraphView } from "../../features/graph/GraphView";
import { ImpactView } from "../../features/impact/ImpactView";
import { RepoTree } from "../../features/tree/RepoTree";
import { useExplorer } from "../../state/explorer";

export function ExplorerPage({ repoId }: { repoId: string }) {
  const nodeId = useExplorer((s) => s.nodeId);
  const view = useExplorer((s) => s.view);
  const setView = useExplorer((s) => s.setView);
  const select = useExplorer((s) => s.select);
  const openRepo = useExplorer((s) => s.openRepo);
  const client = useQueryClient();
  const [treeW, setTreeW] = usePaneWidth("pane.tree", 290, 200, 520);
  const [panelW, setPanelW] = usePaneWidth("pane.panel", 440, 320, 820);
  const [treeOpen, setTreeOpen] = usePaneOpen("pane.tree.open");
  const [panelOpen, setPanelOpen] = usePaneOpen("pane.panel.open");

  // Phím tắt giống VS Code: Ctrl+B ẩn/hiện cây, Ctrl+Alt+B ẩn/hiện panel chi tiết.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== "b") return;
      e.preventDefault();
      if (e.altKey) setPanelOpen(!panelOpen);
      else setTreeOpen(!treeOpen);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [treeOpen, panelOpen, setTreeOpen, setPanelOpen]);

  const repo = useQuery({ queryKey: ["repo", repoId], queryFn: () => api.repo(repoId) });
  const node = useQuery({
    queryKey: ["node", repoId, nodeId],
    queryFn: () => api.node(repoId, nodeId as string),
    enabled: nodeId !== null,
  });
  const rescan = useMutation({
    mutationFn: () => api.rescan(repoId),
    onSettled: () => client.invalidateQueries(),
  });

  if (repo.error) {
    return (
      <>
        <TopBar />
        <main className="page">
          <ErrorBox error={repo.error} />
          <button onClick={() => openRepo(null)}>← Danh sách repo</button>
        </main>
      </>
    );
  }

  const stats = repo.data?.stats;
  // Cột: [cây + thanh kéo | dải ẩn] [giữa] [thanh kéo + panel | dải ẩn] (panel chỉ có khi chọn node).
  const columns = [
    treeOpen ? `${treeW}px 6px` : "var(--rail-w)",
    "minmax(0, 1fr)",
    node.data ? (panelOpen ? `6px ${panelW}px` : "var(--rail-w)") : "",
  ].join(" ");
  const layout = { gridTemplateColumns: columns } as CSSProperties;
  const hasNode = node.data && node.data.kind !== "directory";

  return (
    <>
      <TopBar>
        <span className="topbar-sep" aria-hidden>/</span>
        <span className="repo-title" title={repo.data?.name}>
          {repo.data?.name ?? "…"}
        </span>
        {stats && (
          <span className="topbar-stats">
            {stats.python_files} file · {(stats.nodes.function ?? 0) + (stats.nodes.method ?? 0)} hàm ·{" "}
            {stats.edges.CALLS ?? 0} cạnh gọi
          </span>
        )}
        <SearchBox repoId={repoId} onPick={select} />
        <button onClick={() => rescan.mutate()} disabled={rescan.isPending} title="Quét lại thư mục nguồn">
          {rescan.isPending ? "Đang quét…" : "↻ Quét lại"}
        </button>
      </TopBar>
      {rescan.error && <ErrorBox error={rescan.error} />}
      {repo.data?.status === "failed" && !rescan.error && (
        <div className="callout callout-warn" role="status">
          Lần quét gần nhất lỗi: {repo.data.error}. Đang xem đồ thị của lần quét thành công trước đó.
        </div>
      )}

      <div className="explorer" style={layout}>
        {treeOpen ? (
          <>
            <RepoTree repoId={repoId} onHide={() => setTreeOpen(false)} />
            <Resizer width={treeW} onChange={setTreeW} side="left" label="Đổi độ rộng cây" />
          </>
        ) : (
          <CollapsedRail label="Mã nguồn" side="left" shortcut="Ctrl+B" onOpen={() => setTreeOpen(true)} />
        )}

        <main className="center">
          {nodeId === null ? (
            <EmptyState />
          ) : node.error ? (
            <ErrorBox error={node.error} />
          ) : !node.data ? (
            <Spinner />
          ) : (
            <>
              <div className="center-head">
                <Breadcrumb nodeId={node.data.id} repoName={repo.data?.name ?? "repo"} />
                {hasNode && (
                  <div className="tabs" role="tablist">
                    <button role="tab" aria-selected={view === "graph"} onClick={() => setView("graph")}>
                      Đồ thị gọi
                    </button>
                    <button role="tab" aria-selected={view === "impact"} onClick={() => setView("impact")}>
                      Impact
                    </button>
                  </div>
                )}
              </div>
              {!hasNode ? (
                <div className="empty">
                  <p>Thư mục không có cạnh gọi hàm.</p>
                  <p className="muted">Chọn một file, class hoặc hàm bên trong ở cây bên trái.</p>
                </div>
              ) : view === "graph" ? (
                <GraphView repoId={repoId} node={node.data} />
              ) : (
                <ImpactView repoId={repoId} node={node.data} />
              )}
            </>
          )}
        </main>

        {node.data &&
          (panelOpen ? (
            <>
              <Resizer width={panelW} onChange={setPanelW} side="right" label="Đổi độ rộng panel chi tiết" />
              <NodePanel repoId={repoId} node={node.data} onHide={() => setPanelOpen(false)} />
            </>
          ) : (
            <CollapsedRail label="Chi tiết" side="right" shortcut="Ctrl+Alt+B" onOpen={() => setPanelOpen(true)} />
          ))}
      </div>
    </>
  );
}

function EmptyState() {
  return (
    <div className="empty">
      <h2>Bắt đầu từ một hàm</h2>
      <p className="muted">
        Chọn một file, class hoặc hàm ở cây bên trái, hoặc nhấn <kbd>/</kbd> để tìm theo tên.
      </p>
      <ul className="empty-tips">
        <li>
          <strong>Đồ thị gọi</strong>: ai gọi hàm này (bên trái) và hàm này gọi ai (bên phải).
        </li>
        <li>
          <strong>Impact</strong>: sửa hàm này thì những hàm nào có thể bị ảnh hưởng.
        </li>
        <li>
          <strong>Panel bên phải</strong>: code của hàm và danh sách lời gọi kèm số dòng.
        </li>
      </ul>
    </div>
  );
}
