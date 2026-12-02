import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Link } from "../../app/router";
import { ErrorBox } from "../../components/common";
import { ArrowRightIcon, ShieldCheckIcon } from "../../components/ui/Icons";
import { SnowflakeStage } from "../../components/ui/SnowflakeStage";
import { canViewRepo, useAuthStore } from "../auth/authStore";
import { CONSOLE_PATHS } from "./consolePaths";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

/**
 * Trang chủ console: lời chào, nhắc bảo mật nếu MFA chưa bật, các repo đã quét (từ API thật)
 * và lối tắt. Chỉ hiển thị khi đã đăng nhập (ConsoleLayout nằm trong ProtectedRoute).
 */

const fmt = new Intl.NumberFormat("vi-VN");

export function ConsoleHomePage() {
  const session = useAuthStore((s) => s.session);
  const users = useAuthStore((s) => s.users);
  const repoAccess = useAuthStore((s) => s.repoAccess);
  const repos = useQuery({ queryKey: ["repos"], queryFn: api.repos });

  if (!session) return null;
  const me = users.find((u) => u.id === session.userId);
  const mfaEnabled = me?.mfaEnabled ?? false;
  const isAdmin = me?.role === "admin";
  const firstName = session.name.trim().split(/\s+/).pop() ?? session.name;
  // Developer chỉ thấy repo admin đã cấp quyền.
  const list = (repos.data ?? []).filter((r) =>
    canViewRepo({ session, users, repoAccess }, r.id),
  );
  const recent = [...list]
    .sort((a, b) => (b.scanned_at ?? "").localeCompare(a.scanned_at ?? ""))
    .slice(0, 6);

  return (
    <div className="ce-console-page">
      <div className="ce-console-hero">
        <SnowflakeStage stage={4} size={48} />
        <div>
          <h1 className="ce-console-h1">Chào {firstName}</h1>
          <p className="ce-console-lead">
            Workspace <strong>{session.tenantName}</strong> · {list.length} repo bạn xem được
          </p>
        </div>
      </div>

      {!mfaEnabled ? (
        <div className="ce-callout ce-callout--warn ce-console-alert" role="status">
          <ShieldCheckIcon size={17} />
          <span>
            Tài khoản chưa bật xác thực 2 lớp.{" "}
            <Link to={`${CONSOLE_PATHS.settings}?tab=security`}>Bật MFA ngay</Link> để bảo vệ
            workspace.
          </span>
        </div>
      ) : null}

      <section className="ce-console-section" aria-labelledby="console-recent">
        <div className="ce-console-section-head">
          <h2 id="console-recent" className="ce-console-h2">
            Repo gần đây
          </h2>
          <Link to={CONSOLE_PATHS.repos} className="ce-link-accent-sm">
            Tất cả repo &rarr;
          </Link>
        </div>

        {repos.isLoading ? (
          <div className="spinner" role="status">
            <SnowflakeLoader size={20} /> Đang tải danh sách repo…
          </div>
        ) : repos.error ? (
          <ErrorBox error={repos.error} />
        ) : recent.length === 0 ? (
          <div className="empty">
            <h2>Chưa có repo nào</h2>
            <p className="muted">Thêm một thư mục mã nguồn để dựng bản đồ đầu tiên.</p>
            <p>
              <Link to={CONSOLE_PATHS.repos} className="ce-link-accent">
                Thêm repo &rarr;
              </Link>
            </p>
          </div>
        ) : (
          <ul className="ce-console-repos">
            {recent.map((repo) => {
              const fns = (repo.stats?.nodes.function ?? 0) + (repo.stats?.nodes.method ?? 0);
              const calls = repo.stats?.edges.CALLS ?? 0;
              return (
                <li key={repo.id}>
                  <Link
                    to={`${CONSOLE_PATHS.repos}#/repo/${encodeURIComponent(repo.id)}`}
                    className="ce-console-repo"
                  >
                    <span className="ce-console-repo-name">{repo.name}</span>
                    <span className="ce-console-repo-meta">
                      {repo.status === "ready"
                        ? `${fmt.format(fns)} hàm · ${fmt.format(calls)} cạnh gọi`
                        : repo.status === "failed"
                          ? "Lần quét gần nhất lỗi"
                          : "Đang quét…"}
                    </span>
                    <span className="ce-console-repo-time">
                      {repo.scanned_at
                        ? new Date(repo.scanned_at).toLocaleString("vi-VN")
                        : "Chưa quét"}
                    </span>
                    <ArrowRightIcon size={15} />
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="ce-console-section" aria-labelledby="console-shortcuts">
        <h2 id="console-shortcuts" className="ce-console-h2">
          Lối tắt
        </h2>
        <div className="ce-console-shortcuts">
          {isAdmin ? (
            <Link to={CONSOLE_PATHS.members} className="ce-console-shortcut">
              <strong>Thành viên & quyền repo</strong>
              <span>Mời thành viên và chọn repo từng developer được xem.</span>
            </Link>
          ) : (
            <Link to={CONSOLE_PATHS.repos} className="ce-console-shortcut">
              <strong>Repo của bạn</strong>
              <span>Các repo admin đã cấp quyền cho bạn.</span>
            </Link>
          )}
          <Link to={`${CONSOLE_PATHS.settings}?tab=billing`} className="ce-console-shortcut">
            <strong>Thành viên & gói</strong>
            <span>Xem ai trong workspace và gói đang dùng.</span>
          </Link>
          <Link to="/docs/impact-analysis" className="ce-console-shortcut">
            <strong>Đọc về impact</strong>
            <span>Cách tính phạm vi ảnh hưởng và giới hạn của nó.</span>
          </Link>
        </div>
      </section>
    </div>
  );
}
