import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { showScanBloom } from "../../components/ui/ScanBloom";
import { type FormEvent, useState } from "react";
import { api } from "../../api/client";
import { filesByLanguage } from "../../api/languages";
import type { Repo } from "../../api/types";
import { ErrorBox, Spinner } from "../../components/common";
import { TopBar } from "../../components/TopBar";
import { canViewRepo, currentUserOf, useAuthStore } from "../../features/auth/authStore";
import { useExplorer } from "../../state/explorer";

/**
 * Danh sách repo trong console. Admin thấy mọi repo và thêm được repo mới; developer chỉ
 * thấy repo admin đã cấp quyền (repoAccess) và không thêm hay quét repo.
 */
export function ReposPage() {
  const repos = useQuery({ queryKey: ["repos"], queryFn: api.repos });
  const openRepo = useExplorer((s) => s.openRepo);
  const session = useAuthStore((s) => s.session);
  const users = useAuthStore((s) => s.users);
  const repoAccess = useAuthStore((s) => s.repoAccess);
  const isAdmin = currentUserOf({ session, users })?.role === "admin";
  const visible = (repos.data ?? []).filter((r) => canViewRepo({ session, users, repoAccess }, r.id));

  return (
    <>
      <TopBar />
      <main className="page">
        <section className="page-intro">
          <h1>Repo</h1>
          <p className="muted">
            {isAdmin
              ? "Chọn một repo để xem cây mã nguồn, đồ thị gọi hàm và impact. Thêm repo bằng đường dẫn thư mục trên máy chạy backend."
              : "Các repo admin đã cấp quyền cho bạn. Cần thêm repo? Liên hệ admin của workspace."}
          </p>
        </section>

        {isAdmin ? <AddRepoForm onAdded={(repo) => openRepo(repo.id)} /> : null}

        {repos.error ? (
          <ErrorBox error={repos.error} />
        ) : !repos.data ? (
          <Spinner />
        ) : visible.length === 0 ? (
          <div className="callout">
            {isAdmin
              ? "Chưa có repo nào. Thêm một thư mục ở trên."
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

function AddRepoForm({ onAdded }: { onAdded: (repo: Repo) => void }) {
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

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (path.trim()) add.mutate();
  };

  return (
    <form className="card add-repo" onSubmit={submit}>
      <label className="field field-wide">
        <span>URL GitHub hoặc thư mục repo</span>
        <input
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder="https://github.com/owner/repo hoặc D:\code\my-repo"
          required
          disabled={add.isPending}
        />
      </label>
      <label className="field">
        <span>Tên (tùy chọn)</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={isGitHub ? "mặc định: tên repo" : "mặc định: tên thư mục"}
          disabled={add.isPending}
        />
      </label>
      <button type="submit" className="primary" disabled={add.isPending || !path.trim()}>
        {add.isPending ? "Đang quét…" : "Thêm và quét"}
      </button>
      {add.isPending && <p className="muted small add-note">Repo lớn có thể mất vài giây đến vài chục giây.</p>}
      {add.error && <ErrorBox error={add.error} />}
    </form>
  );
}
