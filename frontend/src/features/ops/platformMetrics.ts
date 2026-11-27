import type { BillingCycle, MockUser, PlanId, TenantPlan } from "../auth/authStore";
import { priceVersionOf, unitPriceOf } from "../pricing/priceBook";

/**
 * Số liệu tổng hợp cho Operator. Chỉ đọc siêu dữ liệu của workspace (tên, ngày tạo, số thành
 * viên, gói); không trả email, tên người dùng, repo hay mã nguồn của công ty nào.
 *
 * Doanh thu ở đây là ước tính từ gói đang chọn và bảng giá (chế độ demo thanh toán), không phải
 * tiền đã thu: bản Beta chưa kết nối cổng thanh toán.
 */

export const TEAMS_MIN_SEATS = 2;

export interface TenantSummary {
  tenantId: string;
  name: string;
  slug: string;
  createdAt: string;
  members: number;
  activeMembers: number;
  admins: number;
  mfaMembers: number;
  /** null: workspace chưa có bản ghi gói (dữ liệu cũ). */
  plan: PlanId | null;
  cycle: BillingCycle | null;
  priceVersion: number | null;
  /** Doanh thu tháng ước tính; null nếu gói báo giá riêng (Enterprise). */
  mrr: number | null;
}

export function buildTenantSummaries(
  users: MockUser[],
  tenantPlans: Record<string, TenantPlan>,
): TenantSummary[] {
  const byTenant = new Map<string, MockUser[]>();
  for (const u of users) {
    const list = byTenant.get(u.tenantId) ?? [];
    list.push(u);
    byTenant.set(u.tenantId, list);
  }
  const out: TenantSummary[] = [];
  for (const [tenantId, members] of byTenant) {
    const active = members.filter((m) => m.isActive !== false);
    const first = members.reduce((a, b) => (b.createdAt < a.createdAt ? b : a), members[0]);
    const tp = tenantPlans[tenantId];
    let mrr: number | null = 0;
    if (tp) {
      const unit = unitPriceOf(priceVersionOf(tp.priceVersion), tp.plan, tp.cycle);
      mrr = unit === null ? null : tp.plan === "teams"
        ? unit * Math.max(TEAMS_MIN_SEATS, active.length)
        : unit;
    }
    out.push({
      tenantId,
      name: first.tenantName,
      slug: first.tenantSlug,
      createdAt: first.createdAt,
      members: members.length,
      activeMembers: active.length,
      admins: active.filter((m) => m.role === "admin").length,
      mfaMembers: active.filter((m) => m.mfaEnabled).length,
      plan: tp?.plan ?? null,
      cycle: tp?.cycle ?? null,
      priceVersion: tp?.priceVersion ?? null,
      mrr,
    });
  }
  return out.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export interface PlatformTotals {
  tenants: number;
  users: number;
  activeUsers: number;
  mrr: number;
  /** Số workspace Enterprise (báo giá riêng, không cộng vào MRR). */
  quotedTenants: number;
  planCounts: Record<PlanId | "none", number>;
  newTenants30d: number;
  mfaRate: number;
}

export function platformTotals(summaries: TenantSummary[], now = Date.now()): PlatformTotals {
  const planCounts: PlatformTotals["planCounts"] = {
    starter: 0,
    pro: 0,
    teams: 0,
    enterprise: 0,
    none: 0,
  };
  let users = 0;
  let activeUsers = 0;
  let mfa = 0;
  let mrr = 0;
  let quoted = 0;
  let recent = 0;
  for (const t of summaries) {
    users += t.members;
    activeUsers += t.activeMembers;
    mfa += t.mfaMembers;
    planCounts[t.plan ?? "none"] += 1;
    if (t.mrr === null) quoted += 1;
    else mrr += t.mrr;
    if (now - Date.parse(t.createdAt) <= 30 * 24 * 60 * 60 * 1000) recent += 1;
  }
  return {
    tenants: summaries.length,
    users,
    activeUsers,
    mrr,
    quotedTenants: quoted,
    planCounts,
    newTenants30d: recent,
    mfaRate: activeUsers === 0 ? 0 : mfa / activeUsers,
  };
}

export const PLAN_LABEL: Record<PlanId | "none", string> = {
  starter: "Starter",
  pro: "Pro",
  teams: "Teams",
  enterprise: "Enterprise",
  none: "Chưa chọn gói",
};
