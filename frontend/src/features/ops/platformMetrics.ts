import type { BillingCycle, PlanId } from "../auth/authStore";

/**
 * Số liệu tổng hợp cho Operator. Chỉ là siêu dữ liệu của workspace (tên, ngày tạo, số thành
 * viên, gói); không có email, tên người dùng, repo hay mã nguồn của công ty nào. Dữ liệu đến từ
 * server (opsOverview.ts), tính ở backend ops/overview.py.
 *
 * Doanh thu là ước tính từ yêu cầu nâng gói đã được duyệt, không phải tiền đã thu.
 */

export interface TenantSummary {
  tenantId: string;
  name: string;
  slug: string;
  createdAt: string;
  members: number;
  activeMembers: number;
  admins: number;
  mfaMembers: number;
  plan: PlanId;
  /** null: chưa có yêu cầu nâng gói được duyệt (Starter, Enterprise hoặc Operator đổi tay). */
  cycle: BillingCycle | null;
  /** Doanh thu tháng ước tính; null nếu gói báo giá riêng (Enterprise). */
  mrr: number | null;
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
    planCounts[t.plan] += 1;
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
