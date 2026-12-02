import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { GitHubRepo, GitHubStatus, Repo } from "../../api/types";
import { ErrorBox, Spinner } from "../../components/common";
import { showScanBloom } from "../../components/ui/ScanBloom";

/**
 * Nguồn code của workspace qua GitHub App (docs/design/github-private-repos-plan.md).
 *
 * - Chưa kết nối: `ConnectSourceCard` chặn việc thêm repo, cho hai lựa chọn: kết nối GitHub,
 *   hoặc tải thư mục lên (chưa làm, hiện "Sắp có").
 * - Đã kết nối: `GitHubRepoPicker` liệt kê repo (kể cả private) App được đọc để chọn quét.
 *
 * Bấm "Kết nối GitHub" là chuyển trang (không phải fetch): backend đặt cookie state rồi
 * chuyển sang GitHub, sau đó GitHub quay về /console/repos?github=connected hoặc
 * ?github_error=<mã>.
 */

const INSTALL_URL = "/api/auth/github/install";

/** Thông báo cho mã lỗi backend trả về sau khi quay về từ GitHub (routers/auth.py). */
const GITHUB_ERRORS: Record<string, string> = {
  github_state: "Phiên kết nối đã hết hạn hoặc không khớp. Bấm \"Kết nối GitHub\" để thử lại.",
  github_denied: "Bạn đã huỷ bước cấp quyền trên GitHub.",
  github_failed: "Không liên lạc được với GitHub. Thử lại sau ít phút.",
  github_forbidden: "Chỉ owner hoặc admin của workspace mới kết nối được GitHub.",
  github_app_disabled: "Máy chủ chưa cấu hình GitHub App.",
  github_not_installed:
    "Chưa thấy App được cài trên tài khoản GitHub của bạn. Bấm \"Kết nối GitHub\" để cài và chọn repo.",
  github_pending:
    "Cài vào organization cần chủ organization duyệt. Hiện chỉ hỗ trợ tài khoản GitHub cá nhân.",
  password_change_required: "Hãy đổi mật khẩu tạm trước khi kết nối GitHub.",
  contract_expired: "Hợp đồng của công ty đã hết hạn.",
  mfa_setup_required: "Công ty yêu cầu bật xác thực 2 lớp trước khi kết nối GitHub.",
  managed_no_link:
    "Tài khoản do công ty cấp không gắn GitHub cá nhân để đăng nhập.",
  github_linked_elsewhere: "Tài khoản GitHub này đã gắn với một tài khoản Codebase Explorer khác.",
  already_linked:
    "Tài khoản của bạn đã gắn một tài khoản GitHub khác. Hãy cài App trên đúng tài khoản GitHub đã gắn (xem Hồ sơ).",
};

export function startGitHubConnect(step: "install" | "authorize" = "install"): void {
  window.location.assign(`${INSTALL_URL}?step=${step}`);
}

/** Đọc `?github=connected` / `?github_error=` một lần rồi xoá khỏi URL. */
export function useGitHubReturnNotice(): { kind: "ok" | "error"; text: string } | null {
  const [notice] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("github") === "connected") {
      return { kind: "ok" as const, text: "Đã kết nối GitHub. Chọn repo bên dưới để quét." };
    }
    const code = params.get("github_error");
    if (code) {
      return { kind: "error" as const, text: GITHUB_ERRORS[code] ?? `Kết nối GitHub lỗi (${code}).` };
    }
    return null;
  });
  const client = useQueryClient();
  useEffect(() => {
    if (!notice) return;
    void client.invalidateQueries({ queryKey: ["github-status"] });
    const url = new URL(window.location.href);
    url.searchParams.delete("github");
    url.searchParams.delete("github_error");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }, [notice, client]);
  return notice;
}

export function useGitHubStatus() {
  return useQuery({ queryKey: ["github-status"], queryFn: api.githubStatus });
}

/** Chưa kết nối: chọn một cách đưa code vào. Upload thư mục làm sau. */
export function ConnectSourceCard({ status }: { status: GitHubStatus }) {
  if (!status.can_manage) {
    return (
      <div className="callout">
        Workspace chưa kết nối nguồn code. Nhờ owner hoặc admin kết nối GitHub để thêm repo.
      </div>
    );
  }
  const reconnect = status.installations.length > 0;
  // Máy chủ chưa cấu hình GitHub App: vẫn chặn thêm repo (nghiệp vụ bắt buộc liên kết
  // GitHub), nhưng nói rõ lỗi nằm ở cấu hình máy chủ chứ không phải ở người dùng.
  const unavailable = !status.app_enabled;
  return (
    <section className="card gh-connect">
      <h2>Kết nối nguồn code</h2>
      {unavailable && (
        <div className="callout callout-error" role="alert">
          Máy chủ chưa cấu hình GitHub App nên chưa kết nối GitHub được. Báo quản trị viên hệ thống
          đặt GITHUB_APP_ID, GITHUB_APP_SLUG và GITHUB_APP_PRIVATE_KEY.
        </div>
      )}
      <p className="muted">
        {reconnect
          ? "GitHub App đã bị gỡ hoặc tạm ngưng trên tài khoản của bạn. Kết nối lại để quét repo."
          : "Bước bắt buộc trước khi thêm repo: chọn cách đưa code vào workspace. Repo private được đọc qua GitHub App với quyền chỉ đọc, chỉ những repo bạn chọn. Đã cài App trên GitHub thì lần sau đăng nhập bằng GitHub, repo sẽ tự hiện."}
      </p>
      <div className="gh-connect-options">
        <div className="gh-option">
          <strong>GitHub</strong>
          <span className="muted small">
            Cài GitHub App trên tài khoản cá nhân, chọn repo (public hoặc private). Không lưu mật
            khẩu hay token dài hạn.
          </span>
          <div className="gh-option-actions">
            <button
              type="button"
              className="primary"
              disabled={unavailable}
              onClick={() => startGitHubConnect("install")}
            >
              Kết nối GitHub
            </button>
            <button
              type="button"
              className="ce-link-button"
              disabled={unavailable}
              onClick={() => startGitHubConnect("authorize")}
            >
              Đã cài App rồi?
            </button>
          </div>
        </div>
        <div className="gh-option gh-option-disabled" aria-disabled="true">
          <strong>
            Tải thư mục lên <span className="chip">Sắp có</span>
          </strong>
          <span className="muted small">Tải file zip của dự án từ máy bạn, không cần GitHub.</span>
          <div className="gh-option-actions">
            <button type="button" disabled>
              Tải lên
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Danh sách repo GitHub App đọc được; bấm để thêm và quét. */
export function GitHubRepoPicker({
  status,
  onAdded,
  onOpen,
}: {
  status: GitHubStatus;
  onAdded: (repo: Repo) => void;
  onOpen: (repoId: string) => void;
}) {
  const client = useQueryClient();
  const repos = useQuery({ queryKey: ["github-repos"], queryFn: api.githubRepos });
  const [filter, setFilter] = useState("");
  const [pending, setPending] = useState<number | null>(null);
  const add = useMutation({
    mutationFn: (r: GitHubRepo) => api.addGitHubRepo(r.url),
    onMutate: (r) => setPending(r.id),
    onSettled: () => setPending(null),
    onSuccess: (repo) => {
      void client.invalidateQueries({ queryKey: ["repos"] });
      void client.invalidateQueries({ queryKey: ["github-repos"] });
      if (repo.status === "ready") {
        showScanBloom(repo);
        onAdded(repo);
      }
    },
  });
  const disconnect = useMutation({
    mutationFn: (id: number) => api.disconnectGitHub(id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["github-status"] });
      void client.invalidateQueries({ queryKey: ["github-repos"] });
    },
  });

  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const all = repos.data?.repos ?? [];
    return q ? all.filter((r) => r.full_name.toLowerCase().includes(q)) : all;
  }, [repos.data, filter]);

  const accounts = status.installations.map((i) => i.account_login).join(", ");

  return (
    <section className="card gh-picker">
      <div className="gh-picker-head">
        <div>
          <h2>Repo trên GitHub</h2>
          <p className="muted small">
            Kết nối với <strong>{accounts}</strong>. Thiếu repo?{" "}
            <button type="button" className="ce-link-button" onClick={() => startGitHubConnect("install")}>
              Chọn thêm repo cho App
            </button>
          </p>
        </div>
        <input
          className="gh-filter"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Lọc theo tên repo"
          aria-label="Lọc repo GitHub"
        />
      </div>

      {repos.error ? (
        <ErrorBox error={repos.error} />
      ) : !repos.data ? (
        <Spinner />
      ) : (
        <>
          {repos.data.unavailable.length > 0 && (
            <div className="callout callout-error">
              GitHub App không còn đọc được tài khoản {repos.data.unavailable.join(", ")} (đã gỡ hoặc
              tạm ngưng).
            </div>
          )}
          {repos.data.truncated && (
            <div className="callout">Tài khoản có rất nhiều repo; danh sách chỉ hiện 1.000 repo đầu.</div>
          )}
          {shown.length === 0 ? (
            <div className="callout">
              {filter ? "Không có repo khớp." : "App chưa được cấp quyền repo nào. Bấm \"Chọn thêm repo cho App\"."}
            </div>
          ) : (
            <ul className="gh-repo-list ce-scroll-quiet">
              {shown.map((r) => (
                <li key={r.id} className="gh-repo-row">
                  <span className="gh-repo-name">
                    {r.full_name}
                    {r.private && <span className="chip">private</span>}
                  </span>
                  {r.added_repo_id ? (
                    <button type="button" onClick={() => onOpen(r.added_repo_id as string)}>
                      Mở
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="primary"
                      disabled={add.isPending}
                      onClick={() => add.mutate(r)}
                    >
                      {pending === r.id ? "Đang quét…" : "Thêm và quét"}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {add.isPending && <p className="muted small">Repo lớn có thể mất vài giây đến vài chục giây.</p>}
      {add.error && <ErrorBox error={add.error} />}

      {status.can_manage && status.installations.length > 0 && (
        <details className="gh-manage">
          <summary className="muted small">Quản lý kết nối</summary>
          <ul>
            {status.installations.map((i) => (
              <li key={i.installation_id} className="small">
                {i.account_login}
                {i.suspended_at ? " (tạm ngưng)" : ""}{" "}
                <button
                  type="button"
                  className="ce-link-button"
                  disabled={disconnect.isPending}
                  onClick={() => {
                    if (window.confirm(`Gỡ kết nối GitHub ${i.account_login} khỏi workspace? Repo đã quét vẫn xem được nhưng không quét lại được.`)) {
                      disconnect.mutate(i.installation_id);
                    }
                  }}
                >
                  Gỡ khỏi workspace
                </button>
              </li>
            ))}
          </ul>
          {disconnect.error && <ErrorBox error={disconnect.error} />}
        </details>
      )}
    </section>
  );
}
