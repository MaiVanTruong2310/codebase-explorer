import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { showScanBloom } from "../../components/ui/ScanBloom";
import { type FormEvent, useState } from "react";
import { api } from "../../api/client";
import { filesByLanguage } from "../../api/languages";
import type { Repo } from "../../api/types";
import { ErrorBox, Spinner } from "../../components/common";
import { TopBar } from "../../components/TopBar";
import { canViewRepo, currentUserOf, useAuthStore } from "../../features/auth/authStore";
import {
  ConnectSourceCard,
  GitHubRepoPicker,
  useGitHubReturnNotice,
  useGitHubStatus,
} from "../../features/github/GitHubSource";
import { useExplorer } from "../../state/explorer";

/**
 * Danh sách repo trong console. Admin thấy mọi repo và thêm được repo mới; developer chỉ
 * thấy repo admin đã cấp quyền (repoAccess) và không thêm hay quét repo.
 *
 * Bắt buộc liên kết GitHub (docs/design/github-private-repos-plan.md), theo `GET /github/status`:
 * - `connect_required`: thay ô thêm repo bằng bước "Kết nối nguồn code" (GitHub, hoặc tải thư
 *   mục lên khi có). Đúng cả khi máy chủ chưa cấu hình App; khi đó bước kết nối báo lỗi cấu
 *   hình, không quay về ô dán link.
 * - đã kết nối: danh sách repo GitHub để chọn, kèm ô dán URL repo công khai của người khác.
 * - chạy cục bộ chưa cấu hình App: ô dán URL như cũ. Ô đường dẫn thư mục chỉ khi `local_scan`.
 */
export function ReposPage() {
  const repos = useQuery({ queryKey: ["repos"], queryFn: api.repos });
  const openRepo = useExplorer((s) => s.openRepo);
  const session = useAuthStore((s) => s.session);
  const users = useAuthStore((s) => s.users);
  const repoAccess = useAuthStore((s) => s.repoAccess);
  const isAdmin = currentUserOf({ session, users })?.role === "admin";
  const visible = (repos.data ?? []).filter((r) => canViewRepo({ session, users, repoAccess }, r.id));
  const github = useGitHubStatus();
  const notice = useGitHubReturnNotice();
  const gh = github.data;
  const required = gh?.connect_required === true;
  const connected = gh?.connected === true;
  const localScan = gh?.local_scan === true;

  return (
    <>
      <TopBar />
      <main className="page">
        <section className="page-intro">
          <h1>Repo</h1>
          <p className="muted">
            {!isAdmin
              ? "Các repo admin đã cấp quyền cho bạn. Cần thêm repo? Liên hệ admin của workspace."
              : required
                ? "Kết nối GitHub để chọn repo (kể cả private) và xem cây mã nguồn, đồ thị gọi hàm và impact."
                : connected
                  ? "Chọn một repo để xem cây mã nguồn, đồ thị gọi hàm và impact. Repo được lấy từ GitHub đã kết nối."
                  : localScan
                    ? "Chạy cục bộ: thêm repo bằng URL GitHub công khai hoặc đường dẫn thư mục trên máy chạy backend."
                    : "Chạy cục bộ: thêm repo bằng URL GitHub công khai."}
          </p>
        </section>

        {notice && (
          <div className={`callout${notice.kind === "error" ? " callout-error" : ""}`} role="status">
            {notice.text}
          </div>
        )}

        {github.error && isAdmin ? <ErrorBox error={github.error} /> : null}
        {gh && required ? <ConnectSourceCard status={gh} /> : null}
        {gh && connected && gh.can_manage ? (
          <GitHubRepoPicker status={gh} onAdded={(repo) => openRepo(repo.id)} onOpen={openRepo} />
        ) : null}
        {isAdmin && gh && !required ? (
          <AddRepoForm onAdded={(repo) => openRepo(repo.id)} githubMode={connected} allowLocal={localScan} />
        ) : null}

        {repos.error ? (
          <ErrorBox error={repos.error} />
        ) : !repos.data ? (
          <Spinner />
        ) : visible.length === 0 ? (
          <div className="callout">
            {isAdmin
              ? required
                ? "Chưa có repo nào. Kết nối GitHub ở trên để chọn repo."
                : connected
                  ? "Chưa có repo nào. Chọn một repo GitHub ở trên."
                  : "Chưa có repo nào. Thêm một repo ở trên."
              : "Bạn chưa được cấp quyền xem repo nào. Liên hệ admin của workspace."}
          </div>
        ) : (
          <ul className="repo-list">
            {visible.map((r) => (
              <li key={r.id}>
                <RepoCard repo={r} onOpen={() => openRepo(r.id)} />
              </li>
            ))}
          </ul>
        )}
      </main>
    </>
  );
}

function RepoCard({ repo, onOpen }: { repo: Repo; onOpen: () => void }) {
  const s = repo.stats;
  // Đã từng quét xong thì có đồ thị để xem: quét lại lỗi vẫn giữ đồ thị và stats của lần
  // trước, nên vẫn cho mở (để xem và bấm quét lại), không khóa theo `status`.
  const hasGraph = repo.scanned_at !== null && s;
  return (
    <button className="repo-card" onClick={onOpen} disabled={!hasGraph}>
      <div className="repo-card-head">
        <span className="repo-name">{repo.name}</span>
        <span className={`status status-${repo.status}`}>{repo.status === "ready" ? "sẵn sàng" : repo.status}</span>
      </div>
      {repo.status === "failed" && (
        <div className="error-text small">
          {hasGraph ? "Lần quét lại lỗi" : "Quét lỗi"}: {repo.error}
        </div>
      )}
      {hasGraph && (
        <div className="repo-stats">
          {filesByLanguage(s).map((l) => (
            <Metric key={l.key} value={l.count} label={`file ${l.name}`} />
          ))}
          <Metric value={s.nodes.class ?? 0} label="class" />
          <Metric value={(s.nodes.function ?? 0) + (s.nodes.method ?? 0)} label="hàm / method" />
          <Metric value={s.edges.CALLS ?? 0} label="cạnh gọi" />
          {s.parse_error_files.length > 0 && <Metric value={s.parse_error_files.length} label="file lỗi cú pháp" warn />}
        </div>
      )}
      {(repo.scanned_at || repo.commit_sha) && (
        <div className="muted small">
          {repo.commit_sha && (
            <>
              Commit <code title={repo.commit_sha}>{repo.commit_sha.slice(0, 7)}</code>
              {repo.scanned_at ? " · " : ""}
            </>
          )}
          {repo.scanned_at && <>Quét lúc {new Date(repo.scanned_at).toLocaleString("vi-VN")}</>}
        </div>
      )}
    </button>
  );
}

function Metric({ value, label, warn }: { value: number; label: string; warn?: boolean }) {
  return (
    <span className={`metric${warn ? " metric-warn" : ""}`}>
      <strong>{value.toLocaleString("vi-VN")}</strong> {label}
    </span>
  );
}

/** `githubMode`: đã kết nối GitHub, ô này để dán URL repo công khai của người khác (repo của
 * mình chọn ở danh sách GitHub). `allowLocal`: nhận cả đường dẫn thư mục (chỉ khi chạy cục bộ). */
function AddRepoForm({
  onAdded,
  githubMode,
  allowLocal,
}: {
  onAdded: (repo: Repo) => void;
  githubMode: boolean;
  allowLocal: boolean;
}) {
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const client = useQueryClient();
  // URL GitHub công khai thì quét từ GitHub (dùng được trên cloud); còn lại là thư mục trên
  // máy chạy backend (chỉ khi chạy cục bộ).
  const isGitHub = /^https:\/\/github\.com\//i.test(path.trim());
  const add = useMutation({
    mutationFn: () =>
      isGitHub
        ? api.addGitHubRepo(path.trim(), name.trim() || undefined)
        : api.addRepo(path.trim(), name.trim() || undefined),
    onSuccess: (repo) => {
      void client.invalidateQueries({ queryKey: ["repos"] });
      setPath("");
      setName("");
      if (repo.status === "ready") {
        showScanBloom(repo);
        onAdded(repo);
      }
    },
  });

  const notGitHub = path.trim() !== "" && !isGitHub && !allowLocal;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (path.trim() && !notGitHub) add.mutate();
  };

  return (
    <form className="card add-repo" onSubmit={submit}>
      <label className="field field-wide">
        <span>
          {githubMode
            ? "Hoặc dán URL repo GitHub công khai"
            : allowLocal
              ? "URL GitHub hoặc thư mục repo"
              : "URL repo GitHub công khai"}
        </span>
        <input
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder={allowLocal ? "https://github.com/owner/repo hoặc D:\\code\\my-repo" : "https://github.com/owner/repo"}
          required
          disabled={add.isPending}
        />
      </label>
      <label className="field">
        <span>Tên (tùy chọn)</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={isGitHub || !allowLocal ? "mặc định: tên repo" : "mặc định: tên thư mục"}
          disabled={add.isPending}
        />
      </label>
      <button type="submit" className="primary" disabled={add.isPending || !path.trim() || notGitHub}>
        {add.isPending ? "Đang quét…" : "Thêm và quét"}
      </button>
      {add.isPending && <p className="muted small add-note">Repo lớn có thể mất vài giây đến vài chục giây.</p>}
      {notGitHub && (
        <p className="error-text small add-note">Chỉ nhận URL dạng https://github.com/owner/repo.</p>
      )}
      {add.error && <ErrorBox error={add.error} />}
    </form>
  );
}
