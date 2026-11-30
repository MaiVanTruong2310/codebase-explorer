import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "../../api/client";
import type { ApiPlanId, BillingCycleId, PlanRequest, PlanRequestStatus } from "../../api/types";
import { useSearchParams } from "../../app/router";
import { Badge, type BadgeVariant } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { PLAN_ORDER, TENANT_PLAN_KEY, useTenantPlan } from "../plan/plan";
import { PLAN_SUMMARY, formatVnd } from "../pricing/pricingData";

/**
 * Nâng gói khi chưa có thanh toán tự động (backend billing/plan_requests.py):
 * owner chọn gói, nhận mã VietQR kèm nội dung chuyển khoản, chuyển tiền, rồi chờ Operator
 * đối chiếu sao kê và duyệt. Gói chỉ đổi khi Operator duyệt; trang này không đổi gói.
 *
 * Số tiền do backend tính (core/plans.py), giao diện chỉ hiển thị con số backend trả về.
 */

export const PLAN_REQUESTS_KEY = ["plan-requests"] as const;
const BILLING_STATUS_KEY = ["billing-status"] as const;

/** Gói tự mua được; Enterprise báo giá theo hợp đồng (trang Liên hệ). */
const PURCHASABLE: ApiPlanId[] = ["pro", "teams"];
const TEAMS_MIN_SEATS = 2;

const STATUS: Record<PlanRequestStatus, { label: string; variant: BadgeVariant }> = {
  pending: { label: "Chờ duyệt", variant: "warn" },
  approved: { label: "Đã duyệt", variant: "success" },
  rejected: { label: "Bị từ chối", variant: "danger" },
  cancelled: { label: "Đã huỷ", variant: "neutral" },
};

const CYCLE_LABEL: Record<BillingCycleId, string> = { monthly: "1 tháng", annual: "12 tháng" };
const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Chỉ owner của workspace được nâng gói.";
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

function rank(plan: ApiPlanId): number {
  return PLAN_ORDER.indexOf(plan);
}

function PaymentCard({ req, onCancel, cancelling }: {
  req: PlanRequest;
  onCancel: () => void;
  cancelling: boolean;
}) {
  const pay = req.payment;
  const copy = (text: string, label: string) => {
    void navigator.clipboard?.writeText(text).then(
      () => toast.success(`Đã chép ${label}`),
      () => toast.warn("Không chép được", "Hãy chép tay."),
    );
  };
  return (
    <Card variant="accent" padding="md">
      <CardHeader>
        <CardTitle>
          Chuyển khoản để nâng lên {PLAN_SUMMARY[req.to_plan].name}{" "}
          <Badge variant="warn" size="sm">Chờ duyệt</Badge>
        </CardTitle>
        <CardDescription>
          Quét mã bằng ứng dụng ngân hàng. Giữ nguyên số tiền và nội dung chuyển khoản. Gói đổi
          sau khi đội vận hành xác nhận đã nhận tiền, thường trong giờ làm việc.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {pay ? (
          <div className="site-cluster" style={{ alignItems: "flex-start", gap: 24 }}>
            <img src={pay.qr_svg} alt={`Mã VietQR chuyển ${formatVnd(pay.amount_vnd)}`}
              width={220} height={220} style={{ background: "#fff", borderRadius: 8 }} />
            <dl className="site-stack site-stack--sm" style={{ margin: 0, minWidth: 240 }}>
              <div><dt className="ce-label">Ngân hàng</dt>
                <dd>{pay.bank_name || `BIN ${pay.bank_bin}`}</dd></div>
              <div><dt className="ce-label">Số tài khoản</dt>
                <dd><code>{pay.account_no}</code>{" "}
                  <Button type="button" variant="ghost" size="sm"
                    onClick={() => copy(pay.account_no, "số tài khoản")}>Chép</Button></dd></div>
              {pay.account_name ? (
                <div><dt className="ce-label">Chủ tài khoản</dt><dd>{pay.account_name}</dd></div>
              ) : null}
              <div><dt className="ce-label">Số tiền</dt>
                <dd><strong>{formatVnd(pay.amount_vnd)}</strong> ({CYCLE_LABEL[req.cycle]}
                  {req.to_plan === "teams" ? `, ${req.seats} seat` : ""})</dd></div>
              <div><dt className="ce-label">Nội dung chuyển khoản</dt>
                <dd><code>{pay.memo}</code>{" "}
                  <Button type="button" variant="ghost" size="sm"
                    onClick={() => copy(pay.memo, "nội dung")}>Chép</Button></dd></div>
            </dl>
          </div>
        ) : (
          <p role="alert" className="ce-text-sm">
            Máy chủ chưa cấu hình tài khoản nhận tiền nên chưa hiện được mã QR. Mã nội dung của
            yêu cầu: <code>{req.reference}</code>.
          </p>
        )}
        <div className="site-cluster site-cluster--sm" style={{ marginTop: 16 }}>
          <Button type="button" variant="secondary" disabled={cancelling}
            onClick={() => {
              if (window.confirm("Huỷ yêu cầu này? Nếu đã chuyển khoản, hãy liên hệ hỗ trợ "
                + "thay vì huỷ.")) onCancel();
            }}>
            Huỷ yêu cầu
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

/** Trang /console/billing. */
export function BillingPage() {
  const client = useQueryClient();
  const [params] = useSearchParams();
  const plan = useTenantPlan().data;
  const requests = useQuery({ queryKey: PLAN_REQUESTS_KEY, queryFn: api.planRequests });
  const billing = useQuery({ queryKey: BILLING_STATUS_KEY, queryFn: api.billingStatus });
  const unavailable = billing.data?.available === false;

  const wanted = params.get("plan");
  const [target, setTarget] = useState<ApiPlanId>(wanted === "teams" ? "teams" : "pro");
  const [cycle, setCycle] = useState<BillingCycleId>(
    params.get("cycle") === "annual" ? "annual" : "monthly");
  const [seats, setSeats] = useState<number>(
    Math.max(TEAMS_MIN_SEATS, Number(params.get("seats")) || TEAMS_MIN_SEATS));

  const refresh = () => {
    void client.invalidateQueries({ queryKey: PLAN_REQUESTS_KEY });
    void client.invalidateQueries({ queryKey: TENANT_PLAN_KEY });
  };
  const create = useMutation({
    mutationFn: () => api.createPlanRequest(target, cycle, target === "teams" ? seats : 1),
    onSuccess: () => {
      toast.success("Đã tạo yêu cầu nâng gói", "Quét mã VietQR để chuyển khoản.");
      refresh();
    },
    onError: (err) => {
      toast.warn("Chưa tạo được yêu cầu", errorText(err));
      void client.invalidateQueries({ queryKey: BILLING_STATUS_KEY });
    },
  });
  const cancel = useMutation({
    mutationFn: (id: string) => api.cancelPlanRequest(id),
    onSuccess: () => {
      toast.success("Đã huỷ yêu cầu");
      refresh();
    },
    onError: (err) => toast.warn("Chưa huỷ được", errorText(err)),
  });

  const pending = requests.data?.find((r) => r.status === "pending");
  const history = requests.data?.filter((r) => r.status !== "pending") ?? [];
  const current = plan?.plan;
  const options = PURCHASABLE.map((id) => ({
    value: id,
    label: PLAN_SUMMARY[id].name,
    disabled: current !== undefined && rank(id) <= rank(current),
  }));
  const canUpgrade = options.some((o) => !o.disabled);
  const targetDisabled = options.find((o) => o.value === target)?.disabled ?? false;

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Nâng gói dịch vụ</h1>
        <p className="ce-console-lead">
          Gói hiện tại: <strong>{current ? PLAN_SUMMARY[current].name : "…"}</strong>. Chưa có
          thanh toán tự động: tạo yêu cầu, chuyển khoản theo mã VietQR, rồi chờ đội vận hành xác
          nhận. Hạ gói hoặc gói Enterprise: liên hệ qua trang <a href="/contact">Liên hệ</a>.
        </p>
      </header>

      {requests.error ? (
        <p role="alert" className="ce-text-sm">{errorText(requests.error)}</p>
      ) : null}

      {pending ? (
        <PaymentCard req={pending} cancelling={cancel.isPending}
          onCancel={() => cancel.mutate(pending.id)} />
      ) : requests.isSuccess ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Tạo yêu cầu nâng gói</CardTitle>
            <CardDescription>
              Số tiền tính theo bảng giá hiện hành và chốt khi tạo yêu cầu.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {unavailable ? (
              <p role="alert" className="ce-text-sm">
                Hệ thống chưa có tài khoản nhận thanh toán nên chưa tạo được mã VietQR. Vui lòng
                báo cho đội vận hành qua trang <a href="/contact">Liên hệ</a>.
              </p>
            ) : null}
            {canUpgrade ? (
              <form className="site-stack site-stack--sm" onSubmit={(e) => {
                e.preventDefault();
                create.mutate();
              }}>
                <div className="ce-profile-form-grid">
                  <SelectField id="billing-plan" label="Gói" value={target} options={options}
                    onChange={(e) => setTarget(e.target.value as ApiPlanId)} />
                  <SelectField id="billing-cycle" label="Chu kỳ" value={cycle}
                    options={[{ value: "monthly", label: "Theo tháng" },
                      { value: "annual", label: "Theo năm (trả trước 12 tháng)" }]}
                    onChange={(e) => setCycle(e.target.value as BillingCycleId)} />
                  {target === "teams" ? (
                    <InputField id="billing-seats" label="Số seat" type="number"
                      min={TEAMS_MIN_SEATS} max={500} value={seats}
                      hint={`Tối thiểu ${TEAMS_MIN_SEATS} seat.`}
                      onChange={(e) => setSeats(Math.max(TEAMS_MIN_SEATS,
                        Math.min(500, Number(e.target.value) || TEAMS_MIN_SEATS)))} />
                  ) : null}
                </div>
                <div>
                  <Button type="submit" variant="primary"
                    disabled={create.isPending || targetDisabled || unavailable}>
                    {create.isPending ? "Đang tạo…" : "Tạo mã VietQR"}
                  </Button>
                </div>
              </form>
            ) : (
              <p className="ce-text-muted-sm">
                Workspace đã ở gói cao nhất tự mua được. Cần Enterprise? Liên hệ qua trang Liên hệ.
              </p>
            )}
          </CardContent>
        </Card>
      ) : null}

      {history.length > 0 ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Yêu cầu trước đây</CardTitle>
          </CardHeader>
          <CardContent>
            <table className="ce-ops-table">
              <thead>
                <tr><th>Ngày tạo</th><th>Gói</th><th>Số tiền</th><th>Nội dung CK</th>
                  <th>Trạng thái</th><th>Ghi chú</th></tr>
              </thead>
              <tbody>
                {history.map((r) => (
                  <tr key={r.id}>
                    <td>{TIME_FMT.format(new Date(r.created_at))}</td>
                    <td>{PLAN_SUMMARY[r.to_plan].name} ({CYCLE_LABEL[r.cycle]})</td>
                    <td>{formatVnd(r.amount_vnd)}</td>
                    <td><code>{r.reference}</code></td>
                    <td><Badge variant={STATUS[r.status].variant} size="sm">
                      {STATUS[r.status].label}</Badge></td>
                    <td>{r.operator_note ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
