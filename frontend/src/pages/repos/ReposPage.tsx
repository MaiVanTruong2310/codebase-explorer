import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "../../api/client";
import type { Repo } from "../../api/types";
import { ErrorBox, Spinner } from "../../components/common";
import { TopBar } from "../../components/TopBar";
import { useExplorer } from "../../state/explorer";

export function ReposPage() {
  const repos = useQuery({ queryKey: ["repos"], queryFn: api.repos });
  const openRepo = useExplorer((s) => s.openRepo);

  return (
    <>
      <TopBar />
      <main className="page">
        <section className="page-intro">
          <h1>Repo đã quét</h1>
          <p className="muted">
            Chọn một repo để xem cây mã nguồn, đồ thị gọi hàm và impact. Thêm repo bằng đường dẫn thư mục trên máy chạy
            backend.
          </p>
        </section>

        <AddRepoForm onAdded={(repo) => openRepo(repo.id)} />

        {repos.error ? (
          <ErrorBox error={repos.error} />
        ) : !repos.data ? (
          <Spinner />
        ) : repos.data.length === 0 ? (
          <div className="callout">Chưa có repo nào. Thêm một thư mục ở trên.</div>
        ) : (
          <ul className="repo-list">
            {repos.data.map((r) => (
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
          <Metric value={s.python_files} label="file .py" />
          <Metric value={s.nodes.class ?? 0} label="class" />
          <Metric value={(s.nodes.function ?? 0) + (s.nodes.method ?? 0)} label="hàm / method" />
          <Metric value={s.edges.CALLS ?? 0} label="cạnh gọi" />
          {s.parse_error_files.length > 0 && <Metric value={s.parse_error_files.length} label="file lỗi cú pháp" warn />}
        </div>
      )}
      {repo.scanned_at && (
        <div className="muted small">Quét lúc {new Date(repo.scanned_at).toLocaleString("vi-VN")}</div>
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
  const add = useMutation({
    mutationFn: () => api.addRepo(path.trim(), name.trim() || undefined),
    onSuccess: (repo) => {
      void client.invalidateQueries({ queryKey: ["repos"] });
      setPath("");
      setName("");
      if (repo.status === "ready") onAdded(repo);
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (path.trim()) add.mutate();
  };

  return (
    <form className="card add-repo" onSubmit={submit}>
      <label className="field field-wide">
        <span>Thư mục repo</span>
        <input
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder="D:\code\my-repo"
          required
          disabled={add.isPending}
        />
      </label>
      <label className="field">
        <span>Tên (tùy chọn)</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="mặc định: tên thư mục"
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
