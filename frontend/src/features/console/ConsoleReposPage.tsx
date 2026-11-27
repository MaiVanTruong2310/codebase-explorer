import { useEffect } from "react";
import { SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { ExplorerPage } from "../../pages/explorer/ExplorerPage";
import { ReposPage } from "../../pages/repos/ReposPage";
import { syncWithHash, useExplorer } from "../../state/explorer";
import { canViewRepo, useAuthStore } from "../auth/authStore";

/**
 * Repo & Explorer trong console, dùng dữ liệu thật qua /api. Vị trí (repo, node, view) giữ
 * trong hash #/repo/<id>?node=..., như Explorer cũ, để tải lại trang hay chia sẻ link vẫn đúng.
 *
 * Developer mở link tới repo chưa được cấp quyền thấy "không tìm thấy" giống repo không tồn
 * tại (404, không phải 403), để không dò được repo nào có trong workspace.
 */
export function ConsoleReposPage() {
  const repoId = useExplorer((s) => s.repoId);
  const openRepo = useExplorer((s) => s.openRepo);
  const allowed = useAuthStore((s) => (repoId ? canViewRepo(s, repoId) : true));

  useEffect(() => syncWithHash(), []);

  if (repoId && !allowed) {
    return (
      <div className="ce-console-page">
        <div className="empty ce-empty--custom">
          <SnowflakeStage stage={3} broken size={64} />
          <h2>Không tìm thấy repo</h2>
          <p className="muted">
            Repo không tồn tại hoặc bạn chưa được cấp quyền xem. Liên hệ admin nếu cần truy cập.
          </p>
          <p>
            <button type="button" className="ce-link-accent ce-link-button" onClick={() => openRepo(null)}>
              Về danh sách repo &rarr;
            </button>
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="app ce-console-app">
      {repoId ? <ExplorerPage repoId={repoId} /> : <ReposPage />}
    </div>
  );
}
