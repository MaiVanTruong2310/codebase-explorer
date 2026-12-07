import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { Link } from "../../app/router";
import { Badge } from "../../components/ui/Badge";
import { WORKSPACE_ROLE_LABEL, useAuthStore } from "../auth/authStore";
import { deviceLabel } from "../auth/LoginIpsCard";
import { type WorkspaceLoginIps, apiErrorMessage, authApi } from "../auth/remoteAuth";
import "../../styles/ops.css";
import { CONSOLE_PATHS } from "./consolePaths";
import { SnowflakeLoader } from "../../components/ui/SnowflakeLoader";

/** Tab chứa thẻ "Phiên đăng nhập và IP" (LoginIpsCard) của chính người dùng. */
const OWN_IPS_PATH = `${CONSOLE_PATHS.settings}?tab=security`;

/**
 * IP đăng nhập của thành viên, theo từng người (owner/admin, workspace công ty Enterprise;
 * Teams là nhóm hợp tác nên không có), dữ liệu từ GET /api/admin/login-ips. Chỉ gồm IP lúc người đó làm việc trong
 * workspace này; IP ở workspace khác hay tài khoản cá nhân của họ không hiện ra. Admin không
 * thấy IP của owner. Mỗi lần mở trang được ghi vào Nhật ký hoạt động, nên trang chỉ tải một
 * lần, không tự tải lại.
 */

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

export function ConsoleLoginIpsPage() {
  const isRemote = useAuthStore((s) => s.session !== null);
  // Đổi workspace thì tải lại: dữ liệu cũ là IP của thành viên workspace trước.
  const tenantId = useAuthStore((s) => s.session?.tenantId ?? null);
  const [data, setData] = useState<WorkspaceLoginIps | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!isRemote) return;
    let alive = true;
    setData(null);
    setError(null);
    authApi
      .memberLoginIps()
      .then((d) => alive && setData(d))
      .catch((e: unknown) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, [isRemote, tenantId]);

  const planBlocked =
    error instanceof ApiError && error.status === 403 && error.message === "company_plan_required";

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">IP đăng nhập</h1>
        <p className="ce-console-lead">
          IP mà máy chủ ghi nhận khi từng thành viên làm việc trong workspace này, theo từng
          người. Một người có thể dùng nhiều máy và nhiều nơi. IP dùng ở workspace khác của họ
          không hiện ở đây. Thành viên chỉ thấy phần đuôi IP của mình. Mỗi lần mở trang này được
          ghi vào Nhật ký hoạt động.
        </p>
      </header>

      {!isRemote ? (
        <p className="ce-text-muted-sm">Cần đăng nhập để xem IP.</p>
      ) : planBlocked ? (
        <p className="ce-text-sm">
          Chỉ workspace công ty (gói Enterprise) mới xem được IP của thành viên.
          IP các phiên của chính bạn nằm ở{" "}
          <Link to={OWN_IPS_PATH}>Bảo mật &amp; MFA → Phiên đăng nhập và IP</Link>.
        </p>
      ) : error ? (
        <p role="alert" className="ce-text-sm">
          Không tải được: {apiErrorMessage(error)}
        </p>
      ) : !data ? (
        <p className="ce-text-muted-sm"><SnowflakeLoader size={16} /> Đang tải...</p>
      ) : (
        <div className="site-stack site-stack--md">
          <p className="ce-text-muted-sm">
            IP được giữ {data.retention_days} ngày kể từ lần cuối thấy.
            {data.hidden_owners > 0
              ? ` Không hiện ${data.hidden_owners} owner (chỉ owner xem được IP của owner).`
              : null}
          </p>
          {data.members.map((m) => (
            <section key={m.user.id} className="site-stack site-stack--sm">
              <h2 className="ce-text-sm site-cluster site-cluster--sm">
                <strong>{m.user.name || m.user.email}</strong>
                <span className="ce-text-muted-sm">{m.user.email}</span>
                <Badge variant="neutral" size="sm">
                  {WORKSPACE_ROLE_LABEL[m.role]}
                </Badge>
                {!m.is_active ? (
                  <Badge variant="warn" size="sm">
                    Đã khoá
                  </Badge>
                ) : null}
              </h2>
              <div className="ce-ops-table-wrap">
                <table className="ce-ops-table">
                  <thead>
                    <tr>
                      <th scope="col">IP</th>
                      <th scope="col">Thiết bị</th>
                      <th scope="col">Thấy lần đầu</th>
                      <th scope="col">Thấy lần cuối</th>
                      <th scope="col">Phiên</th>
                    </tr>
                  </thead>
                  <tbody>
                    {m.items.map((i) => (
                      <tr key={`${i.ip}-${i.first_seen_at}`}>
                        <td className="site-mono">{i.ip}</td>
                        <td>{deviceLabel(i.user_agent)}</td>
                        <td className="site-mono">{TIME_FMT.format(new Date(i.first_seen_at))}</td>
                        <td className="site-mono">{TIME_FMT.format(new Date(i.last_seen_at))}</td>
                        <td>{i.session_active ? "Đang mở" : "Đã đóng"}</td>
                      </tr>
                    ))}
                    {m.items.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="muted">
                          Chưa ghi nhận IP nào trong workspace này.
                        </td>
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
