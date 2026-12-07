import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { ApiPlanId, PlanFeature, TenantPlan } from "../../api/types";
import { Link } from "../../app/router";
import { CONSOLE_PATHS, billingPath } from "../console/consolePaths";
import { PLAN_SUMMARY } from "../pricing/pricingData";

/**
 * Gói của workspace lấy từ backend (GET /api/tenant/plan). Backend mới là nơi chặn quyền
 * (trả 403 plan_limit); phần ở đây chỉ để giao diện khóa sẵn và gợi ý nâng cấp.
 */

export const TENANT_PLAN_KEY = ["tenant-plan"] as const;

export const PLAN_ORDER: ApiPlanId[] = ["starter", "pro", "teams", "enterprise"];

export const FEATURE_LABEL: Record<PlanFeature, string> = {
  impact: "Phân tích ảnh hưởng (impact)",
  tests_for: "Tìm bài test liên quan (tests-for)",
  trace: "Truy vết đường gọi (trace)",
  architecture: "Tổng quan kiến trúc",
  dead_code: "Tìm code chết (dead-code)",
};

/** `enabled = false` cho trang công khai khi chưa đăng nhập hoặc chưa có workspace: gọi API lúc
 * đó chỉ nhận 401/409. */
export function useTenantPlan(enabled = true) {
  return useQuery({
    queryKey: TENANT_PLAN_KEY, queryFn: api.tenantPlan, staleTime: 30_000, enabled,
  });
}

export function planRank(plan: ApiPlanId): number {
  return PLAN_ORDER.indexOf(plan);
}

/** Chưa tải xong gói thì coi như được phép: backend vẫn chặn nếu không đúng. */
export function hasFeature(plan: TenantPlan | undefined, feature: PlanFeature): boolean {
  return plan === undefined || plan.features.includes(feature);
}

/** Hạ gói rồi tải lại mọi dữ liệu (kết quả phụ thuộc gói, ví dụ độ sâu). Nâng gói không đi
 * qua đây: backend trả 402, phải tạo yêu cầu thanh toán (features/billing). */
export function useSetTenantPlan() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (plan: ApiPlanId) => api.setTenantPlan(plan),
    onSuccess: (data) => {
      client.setQueryData(TENANT_PLAN_KEY, data);
      void client.invalidateQueries();
    },
  });
}

/** Thay cho một view khi gói không có tính năng đó. */
export function PlanLockedView({ features }: { features: PlanFeature[] }) {
  const plan = useTenantPlan().data;
  const name = plan ? PLAN_SUMMARY[plan.plan].name : "hiện tại";
  return (
    <section className="impact-pane" aria-label="Tính năng cần nâng cấp gói">
      <div className="callout callout-info" role="status">
        <p>
          <strong>{features.map((f) => FEATURE_LABEL[f]).join(", ")}</strong> chưa có trong gói{" "}
          {name}. Gói Pro trở lên có đầy đủ.
        </p>
        <p>
          Nâng gói bằng chuyển khoản VietQR; gói đổi sau khi đội vận hành xác nhận đã nhận tiền.
        </p>
        <div className="toolbar">
          <Link className="btn-soft" to={billingPath("pro")}>
            Nâng lên Pro
          </Link>
          <a className="btn-soft" href="/pricing">
            Xem bảng giá
          </a>
        </div>
      </div>
    </section>
  );
}

/** Gói hiện tại trên thanh trên cùng của Explorer, kèm lối tới trang nâng gói. */
export function PlanSwitcher() {
  const { data } = useTenantPlan();
  if (!data) return null;
  const repoLimit = data.max_repos === null ? "không giới hạn" : String(data.max_repos);
  return (
    <span
      className="plan-switcher"
      title={`Gói của workspace: ${data.repo_count}/${repoLimit} repo, tối đa ${data.max_files.toLocaleString("vi-VN")} file mỗi repo, độ sâu ${data.max_depth}`}
    >
      <span>Gói</span>
      <strong>{PLAN_SUMMARY[data.plan].name}</strong>
      {data.plan !== "enterprise" ? <Link to={CONSOLE_PATHS.billing}>Nâng cấp</Link> : null}
    </span>
  );
}
