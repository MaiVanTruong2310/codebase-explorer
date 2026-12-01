import { useQuery } from "@tanstack/react-query";
import type { BillingCycle, PlanId } from "../auth/authStore";
import { OpsApiError, opsFetch } from "../maintenance/maintenance";
import type { TenantSummary } from "./platformMetrics";

/**
 * Số liệu tổng hợp toàn nền tảng cho Operator, đọc từ server (`GET /api/ops/overview`,
 * backend ops/overview.py). Trước đây hai trang Tổng quan và Công ty tính từ dữ liệu giả trong
 * localStorage của trình duyệt nên luôn ra 0 với khách thật.
 */

interface ApiTenantOverview {
  tenant_id: string;
  name: string;
  slug: string;
  created_at: string;
  plan: PlanId;
  members: number;
  active_members: number;
  admins: number;
  mfa_members: number;
  cycle: BillingCycle | null;
  mrr: number | null;
}

function toSummary(r: ApiTenantOverview): TenantSummary {
  return {
    tenantId: r.tenant_id,
    name: r.name,
    slug: r.slug,
    createdAt: r.created_at,
    members: r.members,
    activeMembers: r.active_members,
    admins: r.admins,
    mfaMembers: r.mfa_members,
    plan: r.plan,
    cycle: r.cycle,
    mrr: r.mrr,
  };
}

export function useOpsOverview() {
  return useQuery({
    queryKey: ["ops", "overview"] as const,
    queryFn: async () => (await opsFetch<ApiTenantOverview[]>("/overview")).map(toSummary),
    staleTime: 30_000,
    retry: (count, err) => !(err instanceof OpsApiError) && count < 2,
  });
}
