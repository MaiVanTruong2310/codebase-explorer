import { useMemo, useState } from "react";
import { SearchIcon } from "../../components/ui/Icons";
import { useAuthStore } from "../auth/authStore";
import { formatVnd } from "../pricing/pricingData";
import { PLAN_LABEL, buildTenantSummaries } from "./platformMetrics";

const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium" });

/**
 * Danh sách workspace: chỉ siêu dữ liệu (tên, ngày tạo, số thành viên, gói, doanh thu ước tính).
 * Không có email, tên thành viên, repo; không có nút đăng nhập thay hay sửa dữ liệu công ty.
 */
export function OpsTenantsPage() {
  const users = useAuthStore((s) => s.users);
  const tenantPlans = useAuthStore((s) => s.tenantPlans);
  const [query, setQuery] = useState("");
  const summaries = useMemo(() => buildTenantSummaries(users, tenantPlans), [users, tenantPlans]);
  const q = query.trim().toLowerCase();
  const rows = q
    ? summaries.filter((t) => t.name.toLowerCase().includes(q) || t.slug.includes(q))
    : summaries;

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Công ty</h1>
        <p className="ce-console-lead">
          {summaries.length} workspace. Chỉ hiện số liệu để theo dõi gói và tăng trưởng; dữ liệu
          bên trong workspace thuộc về công ty đó.
        </p>
      </header>

      <label className="ce-ops-search">
        <SearchIcon size={16} />
        <span className="sr-only">Tìm công ty</span>
        <input
          type="search"
          placeholder="Tìm theo tên hoặc slug"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>

      <div className="ce-ops-table-wrap">
        <table className="ce-ops-table">
          <thead>
            <tr>
              <th scope="col">Workspace</th>
              <th scope="col">Ngày tạo</th>
              <th scope="col">Thành viên</th>
              <th scope="col">Gói</th>
              <th scope="col">Giá</th>
              <th scope="col" className="is-num">MRR ước tính</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.tenantId}>
                <td>
                  <strong>{t.name}</strong>
                  <span className="ce-ops-sub site-mono">@{t.slug}</span>
                </td>
                <td>{DATE_FMT.format(new Date(t.createdAt))}</td>
                <td>
                  {t.activeMembers}/{t.members}
                  <span className="ce-ops-sub">{t.admins} admin</span>
                </td>
                <td>
                  {PLAN_LABEL[t.plan ?? "none"]}
                  {t.cycle ? (
                    <span className="ce-ops-sub">{t.cycle === "annual" ? "theo năm" : "theo tháng"}</span>
                  ) : null}
                </td>
                <td className="site-mono">{t.priceVersion ? `v${t.priceVersion}` : "—"}</td>
                <td className="is-num site-mono">
                  {t.mrr === null ? "Báo giá" : formatVnd(t.mrr)}
                </td>
              </tr>
            ))}
            {rows.length === 0 ? (
              <tr>
                <td colSpan={6} className="muted">
                  Không có workspace khớp.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
