import { useEffect } from "react";
import { ExplorerPage } from "../../pages/explorer/ExplorerPage";
import { ReposPage } from "../../pages/repos/ReposPage";
import { syncWithHash, useExplorer } from "../../state/explorer";

/**
 * Repo & Explorer trong console, dùng dữ liệu thật qua /api. Vị trí (repo, node, view) giữ
 * trong hash #/repo/<id>?node=..., như Explorer cũ, để tải lại trang hay chia sẻ link vẫn đúng.
 *
 * Quyền xem repo do máy chủ kiểm tra: repo chưa được cấp quyền trả 404 giống repo không tồn
 * tại (không phải 403), để không dò được repo nào có trong workspace.
 */
export function ConsoleReposPage() {
  const repoId = useExplorer((s) => s.repoId);

  useEffect(() => syncWithHash(), []);

  return (
    <div className="app ce-console-app">
      {repoId ? <ExplorerPage repoId={repoId} /> : <ReposPage />}
    </div>
  );
}
