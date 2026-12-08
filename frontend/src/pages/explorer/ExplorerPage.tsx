import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { showScanBloom } from "../../components/ui/ScanBloom";
import { type CSSProperties, useEffect } from "react";
import { api } from "../../api/client";
import { filesByLanguage, totalSourceFiles } from "../../api/languages";
import { Breadcrumb } from "../../components/Breadcrumb";
import { ErrorBox, Spinner } from "../../components/common";
import { toast } from "../../components/ui/Toast";
import { CollapsedRail, Resizer, usePaneOpen, usePaneWidth } from "../../components/Resizer";
import { SearchBox } from "../../components/SearchBox";
import { TopBar } from "../../components/TopBar";
import { NodePanel } from "../../features/function-panel/NodePanel";
import { FileNeighborsView } from "../../features/file-neighbors/FileNeighborsView";
import { HistoryView } from "../../features/history/HistoryView";
import { GraphView } from "../../features/graph/GraphView";
import { ImpactView } from "../../features/impact/ImpactView";
import { RepoOverviewView } from "../../features/overview/RepoOverviewView";
import { TestsForView } from "../../features/tests-for/TestsForView";
import { TraceView } from "../../features/trace/TraceView";
import { RepoTree } from "../../features/tree/RepoTree";
import { UpdatesBar } from "../../features/updates/UpdatesBar";
import { isWorkspaceManager, useAuthStore } from "../../features/auth/authStore";
import {
  PlanLockedView,
  PlanSwitcher,
  TENANT_PLAN_KEY,
  hasFeature,
  useTenantPlan,
} from "../../features/plan/plan";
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
  // Gói của workspace: khóa sẵn tab mà gói không có (backend vẫn là nơi chặn thật).
  const plan = useTenantPlan().data;
  const can = {
    impact: hasFeature(plan, "impact"),
    tests: hasFeature(plan, "tests_for"),
    trace: hasFeature(plan, "trace"),
    overview: hasFeature(plan, "architecture") && hasFeature(plan, "dead_code"),
  };
  const lock = (allowed: boolean) => (allowed ? null : <span aria-label="cần nâng cấp gói"> 🔒</span>);
  const node = useQuery({
    queryKey: ["node", repoId, nodeId],
    queryFn: () => api.node(repoId, nodeId as string),
    enabled: nodeId !== null,
  });
  // Owner/admin và developer quét lại được (backend auth/rbac.py::can_rescan; người không phải
  // owner/admin bị giới hạn tần suất). Workspace Enterprise: developer chỉ quét được khi có
  // quyền maintainer trên repo (PlanLimits.members_can_rescan = False), mà giao diện chưa biết
  // quyền theo repo nên không hiện nút cho họ; read-only có quyền maintainer cũng vậy.
  const isEnterprisePlan = plan?.plan === "enterprise";
  const canRescan = useAuthStore(
    (st) =>
      isWorkspaceManager(st.session?.workspaceRole) ||
      (st.session?.workspaceRole === "developer" && !isEnterprisePlan),
  );
  const rescan = useMutation({
    mutationFn: () => api.rescan(repoId),
    onSuccess: (repo) => showScanBloom(repo),
    onSettled: () => client.invalidateQueries(),
  });
  // Xoá repo: chỉ owner/admin (backend AdminDep). Cần khi hạ gói mà vượt số repo của gói mới.
  const canDelete = useAuthStore((st) => isWorkspaceManager(st.session?.workspaceRole));
  const remove = useMutation({
    mutationFn: () => api.deleteRepo(repoId),
    onSuccess: () => {
      toast.success("Đã xoá repo", repo.data?.name ?? "");
      // Gỡ cache của repo vừa xoá (mọi khoá dạng [loại, repoId, ...]) thay vì invalidate toàn
      // bộ: các query của trang này còn mounted tới lần render sau nên sẽ refetch và nhận 404.
      client.removeQueries({ predicate: (q) => q.queryKey[1] === repoId });
      openRepo(null);
      void client.invalidateQueries({ queryKey: ["repos"] });
      void client.invalidateQueries({ queryKey: TENANT_PLAN_KEY });
      void client.invalidateQueries({ queryKey: ["admin", "audit"] });
    },
    onError: (err) => toast.error("Không xoá được repo", err.message),
  });
  const confirmDelete = () => {
    const name = repo.data?.name ?? "repo này";
    if (window.confirm(
      `Xoá ${name} khỏi workspace? Đồ thị, lịch sử quét và quyền xem của repo sẽ mất, không hoàn `
      + "tác được. Mã nguồn không bị đụng tới; muốn dùng lại thì thêm và quét lại.",
    )) remove.mutate();
  };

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
  const shortSha = repo.data?.commit_sha ? repo.data.commit_sha.slice(0, 7) : null;
  // Cột: [cây + thanh kéo | dải ẩn] [giữa] [thanh kéo + panel | dải ẩn] (panel chỉ có khi chọn node).
  const columns = [
    treeOpen ? `${treeW}px 6px` : "var(--rail-w)",
    "minmax(0, 1fr)",
    node.data ? (panelOpen ? `6px ${panelW}px` : "var(--rail-w)") : "",
  ].join(" ");
  const layout = { gridTemplateColumns: columns } as CSSProperties;
  const hasNode = node.data && node.data.kind !== "directory";
  const repoLevel = view === "overview" || view === "history";

  return (
    <>
      <TopBar>
        <span className="topbar-sep" aria-hidden>/</span>
        <span className="repo-title" title={repo.data?.name}>
          {repo.data?.name ?? "…"}
        </span>
        {stats && (
          <span className="topbar-stats">
            {totalSourceFiles(stats)} file{" "}
            ({filesByLanguage(stats).map((l) => l.name).join(", ")}) ·{" "}
            {(stats.nodes.function ?? 0) + (stats.nodes.method ?? 0)} hàm ·{" "}
            {stats.edges.CALLS ?? 0} cạnh gọi
            {shortSha && (
              <>
                {" · "}
                <code title={`Commit SHA: ${repo.data?.commit_sha ?? ""}`}>{shortSha}</code>
              </>
            )}
            {repo.data?.scanned_at && (
              <> · Quét lúc {new Date(repo.data.scanned_at).toLocaleString("vi-VN")}</>
            )}
          </span>
        )}
        <button
          type="button"
          className={view === "overview" ? "btn-soft" : ""}
          onClick={() => setView(view === "overview" && nodeId !== null ? "graph" : "overview")}
          title="Xem kiến trúc, điểm nóng, vòng import và ứng viên code chết của repo"
        >
          Tổng quan repo
        </button>
        {repo.data?.source_url ? (
          <button
            type="button"
            className={view === "history" ? "btn-soft" : ""}
            onClick={() => setView(view === "history" && nodeId !== null ? "graph" : "history")}
            title="Chọn hai commit để xem hàm nào đổi và nơi nào bị ảnh hưởng"
          >
            Lịch sử commit
          </button>
        ) : null}
        <SearchBox repoId={repoId} onPick={select} />
        <PlanSwitcher />
        {canRescan ? (
          <button onClick={() => rescan.mutate()} disabled={rescan.isPending} title="Quét lại thư mục nguồn">
            {rescan.isPending ? "Đang quét…" : "↻ Quét lại"}
          </button>
        ) : null}
        {canDelete ? (
          <button type="button" onClick={confirmDelete}
            disabled={remove.isPending || rescan.isPending} title="Xoá repo khỏi workspace">
            {remove.isPending ? "Đang xoá…" : "Xoá repo"}
          </button>
        ) : null}
      </TopBar>
      {rescan.error && <ErrorBox error={rescan.error} />}
      <UpdatesBar
        repoId={repoId}
        repo={repo.data}
        canRescan={canRescan}
        rescanning={rescan.isPending}
        onRescan={() => rescan.mutate()}
        onPick={select}
      />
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
          {nodeId === null && !repoLevel ? (
            <EmptyState onOpenOverview={() => setView("overview")} repo={repo.data} />
          ) : !repoLevel && nodeId !== null && node.error ? (
            // Node đã bị xoá (404) vẫn cho mở "Tổng quan repo": nhánh này chỉ chặn khi xem node.
            <ErrorBox error={node.error} />
          ) : !repoLevel && nodeId !== null && !node.data ? (
            <Spinner />
          ) : (
            <>
              <div className="center-head">
                {node.data ? (
                  <Breadcrumb nodeId={node.data.id} repoName={repo.data?.name ?? "repo"} />
                ) : (
                  <div className="breadcrumb">
                    <strong>{repo.data?.name ?? "repo"}</strong>
                    {shortSha && (
                      <span className="chip mono" title={`Commit SHA: ${repo.data?.commit_sha ?? ""}`}>
                        commit: {shortSha}
                      </span>
                    )}
                    {repo.data?.scanned_at && (
                      <span className="muted small">
                        · Quét lúc {new Date(repo.data.scanned_at).toLocaleString("vi-VN")}
                      </span>
                    )}
                  </div>
                )}
                <div className="tabs" role="tablist" aria-label="Chế độ xem">
                  {hasNode && (
                    <>
                      <button role="tab" aria-selected={view === "graph"} onClick={() => setView("graph")}>
                        Đồ thị gọi
                      </button>
                      <button role="tab" aria-selected={view === "impact"} onClick={() => setView("impact")}>
                        Impact{lock(can.impact)}
                      </button>
                      <button role="tab" aria-selected={view === "tests"} onClick={() => setView("tests")}>
                        Bài test{lock(can.tests)}
                      </button>
                      <button role="tab" aria-selected={view === "neighbors"} onClick={() => setView("neighbors")}>
                        Phụ thuộc file
                      </button>
                      <button role="tab" aria-selected={view === "trace"} onClick={() => setView("trace")}>
                        Trace{lock(can.trace)}
                      </button>
                    </>
                  )}
                  <button role="tab" aria-selected={view === "overview"} onClick={() => setView("overview")}>
                    Tổng quan repo{lock(can.overview)}
                  </button>
                  {repo.data?.source_url ? (
                    <button role="tab" aria-selected={view === "history"} onClick={() => setView("history")}>
                      Lịch sử commit{lock(can.impact)}
                    </button>
                  ) : null}
                </div>
              </div>
              {view === "history" ? (
                !repo.data ? (
                  <Spinner />
                ) : !repo.data.source_url ? (
                  <div className="empty">
                    <p>Lịch sử commit chỉ có với repo GitHub.</p>
                    <p className="muted">
                      Repo thư mục cục bộ dùng <code>python -m explorer.worker.commit_compare</code>.
                    </p>
                  </div>
                ) : !plan ? (
                  <Spinner /> // chưa biết gói: không mount để khỏi gọi GitHub rồi mới bị khoá
                ) : can.impact ? (
                  <HistoryView repoId={repoId} maxDepth={plan.max_depth}
                    onPick={(id) => select(id, "impact")} />
                ) : (
                  <PlanLockedView features={["impact"]} />
                )
              ) : view === "overview" ? (
                can.overview ? (
                  <RepoOverviewView repoId={repoId} repo={repo.data} />
                ) : (
                  <PlanLockedView features={["architecture", "dead_code"]} />
                )
              ) : !hasNode || !node.data ? (
                <div className="empty">
                  <p>Thư mục không có cạnh gọi hàm.</p>
                  <p className="muted">Chọn một file, class hoặc hàm bên trong ở cây bên trái, hoặc mở Tổng quan repo.</p>
                </div>
              ) : view === "graph" ? (
                <GraphView repoId={repoId} node={node.data} />
              ) : view === "impact" ? (
                can.impact ? (
                  <ImpactView repoId={repoId} node={node.data} />
                ) : (
                  <PlanLockedView features={["impact"]} />
                )
              ) : view === "tests" ? (
                can.tests ? (
                  <TestsForView repoId={repoId} node={node.data} />
                ) : (
                  <PlanLockedView features={["tests_for"]} />
                )
              ) : view === "neighbors" ? (
                <FileNeighborsView repoId={repoId} node={node.data} />
              ) : can.trace ? (
                <TraceView repoId={repoId} node={node.data} />
              ) : (
                <PlanLockedView features={["trace"]} />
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

function EmptyState({
  onOpenOverview,
  repo,
}: {
  onOpenOverview: () => void;
  repo?: { commit_sha: string | null; scanned_at: string | null };
}) {
  return (
    <div className="empty">
      <h2>Bắt đầu từ một hàm hoặc xem tổng quan repo</h2>
      <p className="muted">
        Chọn một file, class hoặc hàm ở cây bên trái, hoặc nhấn <kbd>/</kbd> để tìm theo tên.
      </p>
      {repo && (repo.commit_sha || repo.scanned_at) && (
        <p className="muted small">
          {repo.commit_sha && (
            <>
              Commit <code>{repo.commit_sha.slice(0, 7)}</code>
              {repo.scanned_at ? " · " : ""}
            </>
          )}
          {repo.scanned_at && <>Quét lúc {new Date(repo.scanned_at).toLocaleString("vi-VN")}</>}
        </p>
      )}
      <p>
        <button type="button" className="primary" onClick={onOpenOverview}>
          Mở Tổng quan kiến trúc & Code chết →
        </button>
      </p>
      <ul className="empty-tips">
        <li>
          <strong>Đồ thị gọi</strong>: ai gọi hàm này (bên trái) và hàm này gọi ai (bên phải).
        </li>
        <li>
          <strong>Impact</strong>: sửa hàm này thì những hàm, bài test và điểm vào nào bị ảnh hưởng.
        </li>
        <li>
          <strong>Bài test / Phụ thuộc file / Trace</strong>: tìm bài test kiểm thử hàm, phụ thuộc giữa các file, và
          đường gọi ngắn nhất tới một node đích.
        </li>
        <li>
          <strong>Tổng quan repo</strong>: số liệu kiến trúc, điểm nóng (hotspots), vòng import và ứng viên code chết.
        </li>
      </ul>
    </div>
  );
}
