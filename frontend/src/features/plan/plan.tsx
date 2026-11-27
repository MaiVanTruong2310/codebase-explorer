import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { ApiPlanId, PlanFeature, TenantPlan } from "../../api/types";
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

export function useTenantPlan() {
  return useQuery({ queryKey: TENANT_PLAN_KEY, queryFn: api.tenantPlan, staleTime: 30_000 });
}

/** Chưa tải xong gói thì coi như được phép: backend vẫn chặn nếu không đúng. */
export function hasFeature(plan: TenantPlan | undefined, feature: PlanFeature): boolean {
  return plan === undefined || plan.features.includes(feature);
}

/** Đổi gói rồi tải lại mọi dữ liệu (kết quả phụ thuộc gói, ví dụ độ sâu). */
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
  const setPlan = useSetTenantPlan();
  const name = plan ? PLAN_SUMMARY[plan.plan].name : "hiện tại";
  return (
    <section className="impact-pane" aria-label="Tính năng cần nâng cấp gói">
      <div className="callout callout-info" role="status">
        <p>
          <strong>{features.map((f) => FEATURE_LABEL[f]).join(", ")}</strong> chưa có trong gói{" "}
          {name}. Gói Pro trở lên có đầy đủ; có thể dùng thử trong Demo Sandbox.
        </p>
        <p>Bản Beta chưa thu phí: đổi gói có hiệu lực ngay cho cả workspace.</p>
        <div className="toolbar">
          <button
            type="button"
            className="primary"
            disabled={setPlan.isPending}
            onClick={() => setPlan.mutate("pro")}
          >
            {setPlan.isPending ? "Đang đổi gói…" : "Nâng lên Pro"}
          </button>
          <a className="btn-soft" href="/pricing">
            Xem bảng giá
          </a>
        </div>
        {setPlan.error ? <p role="alert">{String(setPlan.error.message)}</p> : null}
      </div>
    </section>
  );
}

/** Ô chọn gói trên thanh trên cùng của Explorer. */
export function PlanSwitcher() {
  const { data } = useTenantPlan();
  const setPlan = useSetTenantPlan();
  if (!data) return null;
  const repoLimit = data.max_repos === null ? "không giới hạn" : String(data.max_repos);
  return (
    <label
      className="plan-switcher"
      title={`Gói của workspace: ${data.repo_count}/${repoLimit} repo, tối đa ${data.max_files.toLocaleString("vi-VN")} file mỗi repo, độ sâu ${data.max_depth}`}
    >
      <span>Gói</span>
      <select
        value={data.plan}
        disabled={setPlan.isPending}
        onChange={(e) => setPlan.mutate(e.target.value as ApiPlanId)}
        aria-label="Gói dịch vụ của workspace"
      >
        {PLAN_ORDER.map((id) => (
          <option key={id} value={id}>
            {PLAN_SUMMARY[id].name}
          </option>
        ))}
      </select>
    </label>
  );
}
