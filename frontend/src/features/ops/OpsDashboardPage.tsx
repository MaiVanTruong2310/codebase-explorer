import { useMemo } from "react";
import { Link } from "../../app/router";
import { InfoIcon } from "../../components/ui/Icons";
import type { PlanId } from "../auth/authStore";
import { useAuthStore } from "../auth/authStore";
import { formatVnd } from "../pricing/pricingData";
import { useLatestPrices } from "../pricing/priceBook";
import { OPS_PATHS } from "./OpsLayout";
import { PLAN_LABEL, buildTenantSummaries, platformTotals } from "./platformMetrics";

const PLAN_ORDER: (PlanId | "none")[] = ["starter", "pro", "teams", "enterprise", "none"];

/** Tổng quan nền tảng: chỉ số tổng hợp, không có dữ liệu riêng của công ty nào. */
export function OpsDashboardPage() {
  const users = useAuthStore((s) => s.users);
  const tenantPlans = useAuthStore((s) => s.tenantPlans);
  const latest = useLatestPrices();
  const summaries = useMemo(() => buildTenantSummaries(users, tenantPlans), [users, tenantPlans]);
  const totals = useMemo(() => platformTotals(summaries), [summaries]);
  const grandfathered = summaries.filter(
    (t) => t.priceVersion !== null && t.priceVersion < latest.version && t.plan !== "starter",
  ).length;
  const maxPlan = Math.max(1, ...PLAN_ORDER.map((p) => totals.planCounts[p]));

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Tổng quan nền tảng</h1>
        <p className="ce-console-lead">
          Số liệu tổng hợp trên mọi workspace. Operator không xem được repo, mã nguồn hay thông
          tin cá nhân của thành viên.
        </p>
      </header>

      <p className="ce-ops-note">
        <InfoIcon size={16} />
        <span>
          <strong>Thanh toán đang ở chế độ demo.</strong> Doanh thu dưới đây là ước tính từ gói
          workspace đang chọn và bảng giá, chưa phải tiền đã thu. Bản Beta chưa kết nối cổng
          thanh toán; dữ liệu là của trình duyệt này.
        </span>
      </p>

      <section className="ce-ops-kpis" aria-label="Chỉ số chính">
        <div className="ce-ops-kpi">
          <span className="ce-ops-kpi-label">Doanh thu tháng ước tính</span>
          <strong className="ce-ops-kpi-value">{formatVnd(totals.mrr)}</strong>
          <span className="ce-ops-kpi-sub">
            ARR ước tính {formatVnd(totals.mrr * 12)}
            {totals.quotedTenants > 0 ? ` · ${totals.quotedTenants} Enterprise báo giá riêng` : ""}
          </span>
        </div>
        <div className="ce-ops-kpi">
          <span className="ce-ops-kpi-label">Công ty (workspace)</span>
          <strong className="ce-ops-kpi-value">{totals.tenants}</strong>
          <span className="ce-ops-kpi-sub">{totals.newTenants30d} mới trong 30 ngày</span>
        </div>
        <div className="ce-ops-kpi">
          <span className="ce-ops-kpi-label">Người dùng</span>
          <strong className="ce-ops-kpi-value">{totals.users}</strong>
          <span className="ce-ops-kpi-sub">{totals.activeUsers} đang hoạt động</span>
        </div>
        <div className="ce-ops-kpi">
          <span className="ce-ops-kpi-label">Tỉ lệ bật MFA</span>
          <strong className="ce-ops-kpi-value">{Math.round(totals.mfaRate * 100)}%</strong>
          <span className="ce-ops-kpi-sub">trên người dùng đang hoạt động</span>
        </div>
      </section>

      <div className="ce-ops-grid2">
        <section className="ce-console-section">
          <div className="ce-console-section-head">
            <h2 className="ce-console-h2">Phân bố gói</h2>
            <Link to={OPS_PATHS.tenants} className="ce-link-accent">
              Xem công ty &rarr;
            </Link>
          </div>
          <ul className="ce-ops-bars">
            {PLAN_ORDER.filter((p) => p !== "none" || totals.planCounts.none > 0).map((p) => (
              <li key={p}>
                <span className="ce-ops-bar-label">{PLAN_LABEL[p]}</span>
                <span className="ce-ops-bar-track" aria-hidden="true">
                  <span
                    className="ce-ops-bar-fill"
                    style={{ width: `${(totals.planCounts[p] / maxPlan) * 100}%` }}
                  />
                </span>
                <span className="ce-ops-bar-value site-mono">{totals.planCounts[p]}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="ce-console-section">
          <div className="ce-console-section-head">
            <h2 className="ce-console-h2">Bảng giá đang áp dụng</h2>
            <Link to={OPS_PATHS.pricing} className="ce-link-accent">
              Sửa giá &rarr;
            </Link>
          </div>
          <dl className="ce-ops-dl">
            <dt>Phiên bản</dt>
            <dd className="site-mono">v{latest.version}</dd>
            <dt>Pro</dt>
            <dd className="site-mono">{formatVnd(latest.prices.pro.monthly)}/tháng</dd>
            <dt>Teams</dt>
            <dd className="site-mono">{formatVnd(latest.prices.teams.monthly)}/seat/tháng</dd>
            <dt>Giữ giá cũ</dt>
            <dd>{grandfathered} workspace trả phí đang dùng phiên bản giá trước</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
