import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError, api } from "../../api/client";
import type {
  ApiPlanId, BillingCycleId, PlanRequest, PlanRequestStatus, TenantPlan,
} from "../../api/types";
import { useSearchParams } from "../../app/router";
import { Badge, type BadgeVariant } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../auth/authStore";
import { authApi } from "../auth/remoteAuth";
import { PLAN_ORDER, TENANT_PLAN_KEY, useTenantPlan } from "../plan/plan";
import { PLAN_SUMMARY, formatVnd } from "../pricing/pricingData";
import { formatDate, periodInfo } from "./planPeriod";

/**
 * Nâng gói và gia hạn khi chưa có thanh toán tự động (backend billing/plan_requests.py,
 * billing/period.py): owner chọn gói (gói cao hơn để nâng, hoặc chính gói đang dùng để gia
 * hạn), nhận mã VietQR kèm nội dung chuyển khoản, chuyển tiền, rồi chờ Operator đối chiếu sao
 * kê và duyệt. Gói và kỳ hạn chỉ đổi khi Operator duyệt; trang này không đổi gói.
 *
 * Số tiền và ngày hết hạn do backend tính, giao diện chỉ hiển thị con số backend trả về.
 */

export const PLAN_REQUESTS_KEY = ["plan-requests"] as const;
const BILLING_STATUS_KEY = ["billing-status"] as const;

/** Gói tự mua được; Enterprise báo giá theo hợp đồng (trang Liên hệ). */
const PURCHASABLE: ApiPlanId[] = ["pro", "teams"];
const TEAMS_MIN_SEATS = 2;
// Phải khớp backend core/plans.py::TEAMS_MAX_SEATS.
const TEAMS_MAX_SEATS = 500;

/** Số seat hợp lệ: số nguyên trong [TEAMS_MIN_SEATS, TEAMS_MAX_SEATS]; giá trị không phải số
 * (ô trống, `?seats=abc`) về mức tối thiểu. */
function clampSeats(value: number): number {
  if (!Number.isFinite(value)) return TEAMS_MIN_SEATS;
  return Math.min(TEAMS_MAX_SEATS, Math.max(TEAMS_MIN_SEATS, Math.trunc(value)));
}

const STATUS: Record<PlanRequestStatus, { label: string; variant: BadgeVariant }> = {
  pending: { label: "Chờ duyệt", variant: "warn" },
  approved: { label: "Đã duyệt", variant: "success" },
  rejected: { label: "Bị từ chối", variant: "danger" },
  cancelled: { label: "Đã huỷ", variant: "neutral" },
};

const CYCLE_LABEL: Record<BillingCycleId, string> = { monthly: "1 tháng", annual: "12 tháng" };
const CYCLE_NAME: Record<BillingCycleId, string> = { monthly: "Theo tháng", annual: "Theo năm" };
const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Chỉ owner của workspace được nâng gói hoặc gia hạn.";
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

function rank(plan: ApiPlanId): number {
  return PLAN_ORDER.indexOf(plan);
}

function requestTitle(req: PlanRequest): string {
  const name = PLAN_SUMMARY[req.to_plan].name;
  return req.kind === "renewal" ? `Gia hạn ${name}` : `Nâng lên ${name}`;
}

/** Gói đang dùng: ngày đăng ký, kỳ hạn, hạn chót gia hạn. */
function SubscriptionCard({ plan, contractEndsAt, onRenew }: {
  plan: TenantPlan;
  /** Ngày hết hạn hợp đồng Enterprise (/me/flags), null nếu hợp đồng không ghi hạn. */
  contractEndsAt: string | null;
  onRenew?: () => void;
}) {
  const info = periodInfo(plan);
  const badge = info.state === "grace"
    ? <Badge variant="danger" size="sm">Đã hết hạn</Badge>
    : info.state === "expiring"
      ? <Badge variant="warn" size="sm">Sắp hết hạn</Badge>
      : info.state === "active"
        ? <Badge variant="success" size="sm">Đang hoạt động</Badge>
        : null;
  return (
    <Card variant={info.state === "grace" || info.state === "expiring" ? "accent" : "default"}
      padding="md">
      <CardHeader>
        <CardTitle>Gói hiện tại: {PLAN_SUMMARY[plan.plan].name} {badge}</CardTitle>
        {info.state === "grace" ? (
          <CardDescription role="alert">
            Gói đã hết hạn ngày {formatDate(plan.plan_expires_at)}. Gia hạn trước{" "}
            {formatDate(plan.renew_by)} (còn {Math.max(info.graceDaysLeft ?? 0, 0)} ngày), nếu
            không workspace sẽ về Starter. Repo và thành viên vẫn được giữ.
          </CardDescription>
        ) : info.state === "expiring" ? (
          <CardDescription>
            Còn {info.daysLeft} ngày. Gia hạn sớm không mất ngày nào: kỳ mới nối tiếp ngày hết
            hạn hiện tại.
          </CardDescription>
        ) : null}
      </CardHeader>
      <CardContent>
        <dl className="ce-profile-kms-grid" style={{ margin: 0 }}>
          <div className="ce-field"><dt className="ce-label">Ngày đăng ký gói</dt>
            <dd className="ce-profile-readonly-box">
              {plan.plan_started_at ? formatDate(plan.plan_started_at) : "—"}</dd></div>
          <div className="ce-field">
            <dt className="ce-label">
              {plan.plan === "enterprise" ? "Hết hạn hợp đồng" : "Hết hạn"}
            </dt>
            <dd className="ce-profile-readonly-box">
              {plan.plan === "enterprise"
                // Enterprise không có kỳ gói trả trước: hạn là ngày hết hạn hợp đồng
                // (tenant_contracts.ends_at), cùng nguồn với dải cảnh báo đầu trang.
                ? contractEndsAt ? formatDate(contractEndsAt) : "Theo hợp đồng, không ghi hạn"
                : plan.plan_expires_at
                  ? formatDate(plan.plan_expires_at)
                    + (info.daysLeft !== null && info.daysLeft > 0
                      ? ` (còn ${info.daysLeft} ngày)` : "")
                  : plan.plan === "starter" ? "Miễn phí, không có kỳ hạn" : "Không có kỳ hạn"}
            </dd></div>
          {plan.plan_cycle ? (
            <div className="ce-field"><dt className="ce-label">Chu kỳ</dt>
              <dd className="ce-profile-readonly-box">
                {CYCLE_NAME[plan.plan_cycle]}
                {plan.plan === "teams" && plan.plan_seats ? ` · ${plan.plan_seats} seat` : ""}
              </dd></div>
          ) : null}
          <div className="ce-field"><dt className="ce-label">Workspace tạo ngày</dt>
            <dd className="ce-profile-readonly-box">{formatDate(plan.workspace_created_at)}</dd>
          </div>
        </dl>
        {onRenew ? (
          <div style={{ marginTop: 16 }}>
            <Button type="button" variant={info.state === "active" ? "secondary" : "primary"}
              onClick={onRenew}>
              Gia hạn {PLAN_SUMMARY[plan.plan].name}
            </Button>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function PaymentCard({ req, paidSeats, onCancel, cancelling }: {
  req: PlanRequest;
  /** Số seat Teams đã trả của kỳ hiện tại (null nếu không phải Teams hoặc chưa có). */
  paidSeats: number | null;
  onCancel: () => void;
  cancelling: boolean;
}) {
  const pay = req.payment;
  // Gia hạn Teams với nhiều seat hơn: kỳ mới bắt đầu lúc duyệt, không nối tiếp kỳ cũ
  // (backend billing/period.py::apply_approved).
  const addsSeats = req.kind === "renewal" && req.to_plan === "teams"
    && paidSeats !== null && req.seats > paidSeats;
  const afterApproval = addsSeats
    ? "Số seat mới và kỳ mới bắt đầu khi đội vận hành xác nhận đã nhận tiền."
    : req.kind === "renewal"
      ? "Kỳ mới được cộng sau khi đội vận hành xác nhận đã nhận tiền."
      : "Gói đổi sau khi đội vận hành xác nhận đã nhận tiền.";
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
          Chuyển khoản để {requestTitle(req).toLowerCase()}{" "}
          <Badge variant="warn" size="sm">Chờ duyệt</Badge>
        </CardTitle>
        <CardDescription>
          Quét mã bằng ứng dụng ngân hàng. Giữ nguyên số tiền và nội dung chuyển khoản.{" "}
          {afterApproval} Thường trong giờ làm việc.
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

/** Trang /console/billing. `?plan=` chọn sẵn gói (gói đang dùng là gia hạn). */
export function BillingPage() {
  const client = useQueryClient();
  const [params] = useSearchParams();
  const plan = useTenantPlan().data;
  // Yêu cầu nâng gói, gia hạn và trạng thái thanh toán chỉ dành cho owner (backend OwnerDep);
  // người khác chỉ xem gói hiện tại, không gọi các API đó để khỏi nhận 403.
  const isOwner = useAuthStore((s) => s.session?.workspaceRole === "owner");
  const session = useAuthStore((s) => s.session);
  // Cùng khoá với ConsoleLayout nên dùng lại dữ liệu đã tải; cần cho ngày hết hạn hợp đồng.
  const flags = useQuery({
    queryKey: ["me", "flags", session?.userId, session?.tenantId],
    queryFn: authApi.meFlags,
    enabled: session !== null,
  });
  const requests = useQuery({
    queryKey: PLAN_REQUESTS_KEY, queryFn: api.planRequests, enabled: isOwner,
  });
  const billing = useQuery({
    queryKey: BILLING_STATUS_KEY, queryFn: api.billingStatus, enabled: isOwner,
  });
  const unavailable = billing.data?.available === false;

  const wanted = params.get("plan");
  const [picked, setPicked] = useState<ApiPlanId | null>(
    wanted === "teams" || wanted === "pro" ? wanted : null);
  const [cycle, setCycle] = useState<BillingCycleId>(
    params.get("cycle") === "annual" ? "annual" : "monthly");
  // Giữ nguyên chuỗi người dùng đang gõ; chỉ kẹp về [2, 500] khi rời ô hoặc khi gửi, để gõ
  // "10" từ ô trống không bị nhảy thành 2 rồi 20.
  const seatsParam = params.get("seats");
  const [seatsText, setSeatsText] = useState<string>(
    String(clampSeats(Number(seatsParam))));
  const seats = clampSeats(Number(seatsText));
  // Mở thẳng trang (không có ?seats=) khi đang dùng Teams: lấy số seat đã trả làm mặc định, để
  // gia hạn ngay không bị backend báo seats_below_paid. Người dùng đã sửa ô thì không ghi đè.
  const [seatsTouched, setSeatsTouched] = useState(false);
  const paidSeats = plan?.plan === "teams" ? plan.plan_seats : null;
  useEffect(() => {
    if (!seatsParam && !seatsTouched && paidSeats) setSeatsText(String(clampSeats(paidSeats)));
  }, [seatsParam, seatsTouched, paidSeats]);

  const current = plan?.plan;
  // Gói thấp hơn gói hiện tại không mua được (hạ gói không cần trả tiền); gói hiện tại là
  // gia hạn.
  const options = PURCHASABLE.map((id) => ({
    value: id,
    label: id === current ? `Gia hạn ${PLAN_SUMMARY[id].name}` : PLAN_SUMMARY[id].name,
    disabled: current !== undefined && rank(id) < rank(current),
  }));
  const firstEnabled = options.find((o) => !o.disabled)?.value;
  const target: ApiPlanId | undefined =
    picked && !options.find((o) => o.value === picked)?.disabled ? picked
      : plan?.renewable && plan.plan_expires_at ? plan.plan : firstEnabled;
  const renewing = target !== undefined && target === current;

  const refresh = () => {
    void client.invalidateQueries({ queryKey: PLAN_REQUESTS_KEY });
    void client.invalidateQueries({ queryKey: TENANT_PLAN_KEY });
  };
  const create = useMutation({
    mutationFn: () => {
      if (!target) throw new Error("chưa chọn gói");
      return api.createPlanRequest(target, cycle, target === "teams" ? seats : 1);
    },
    onSuccess: (req) => {
      toast.success(req.kind === "renewal" ? "Đã tạo yêu cầu gia hạn" : "Đã tạo yêu cầu nâng gói",
        "Quét mã VietQR để chuyển khoản.");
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

  const startRenew = () => {
    if (!plan) return;
    setPicked(plan.plan);
    if (plan.plan_cycle) setCycle(plan.plan_cycle);
    if (plan.plan === "teams" && plan.plan_seats) setSeatsText(String(plan.plan_seats));
    document.getElementById("billing-form")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Gói dịch vụ và thanh toán</h1>
        <p className="ce-console-lead">
          Chưa có thanh toán tự động: tạo yêu cầu nâng gói hoặc gia hạn, chuyển khoản theo mã
          VietQR, rồi chờ đội vận hành xác nhận. Hạ gói: owner chọn gói thấp hơn ở trang{" "}
          <a href="/pricing">Bảng giá</a> (có hiệu lực ngay).
          {plan?.plan === "enterprise" ? null : (
            <> Gói Enterprise: liên hệ qua trang <a href="/contact">Liên hệ</a>.</>
          )}
        </p>
      </header>

      {plan ? (
        <SubscriptionCard plan={plan} contractEndsAt={flags.data?.contract_ends_at ?? null}
          onRenew={isOwner && plan.renewable && !pending ? startRenew : undefined} />
      ) : null}

      {!isOwner ? (
        <div className="ce-callout ce-callout--info" role="status">
          Chỉ owner của workspace nâng gói, gia hạn và xem lịch sử thanh toán. Liên hệ owner nếu
          cần đổi gói.
        </div>
      ) : null}

      {requests.error ? (
        <p role="alert" className="ce-text-sm">{errorText(requests.error)}</p>
      ) : null}

      {pending ? (
        <PaymentCard req={pending} cancelling={cancel.isPending}
          paidSeats={plan?.plan === "teams" ? plan.plan_seats ?? null : null}
          onCancel={() => cancel.mutate(pending.id)} />
      ) : requests.isSuccess ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle id="billing-form">
              {renewing ? `Gia hạn ${PLAN_SUMMARY[target].name}` : "Nâng gói"}
            </CardTitle>
            <CardDescription>
              Số tiền tính theo bảng giá hiện hành và chốt khi tạo yêu cầu.{" "}
              {renewing && target === "teams" && plan?.plan_seats && seats > plan.plan_seats
                ? "Thêm seat: số seat mới có hiệu lực ngay nên kỳ mới bắt đầu khi được duyệt, "
                  + "phần còn lại của kỳ hiện tại không được quy đổi."
                : renewing
                ? "Kỳ mới nối tiếp ngày hết hạn hiện tại (nếu gói còn hạn hoặc đang trong thời "
                  + "gian ân hạn). Gói còn hạn thì không giảm được số seat."
                : plan?.plan_expires_at
                  ? "Nâng gói giữa kỳ: kỳ mới bắt đầu khi được duyệt, phần còn lại của kỳ hiện "
                    + "tại không được quy đổi."
                  : "Kỳ hạn bắt đầu khi được duyệt."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {unavailable ? (
              <p role="alert" className="ce-text-sm">
                Hệ thống chưa có tài khoản nhận thanh toán nên chưa tạo được mã VietQR. Vui lòng
                báo cho đội vận hành qua trang <a href="/contact">Liên hệ</a>.
              </p>
            ) : null}
            {target ? (
              <form className="site-stack site-stack--sm" onSubmit={(e) => {
                e.preventDefault();
                setSeatsText(String(seats)); // hiện đúng số seat sẽ tính tiền
                create.mutate();
              }}>
                <div className="ce-profile-form-grid">
                  <SelectField id="billing-plan" label="Gói" value={target} options={options}
                    onChange={(e) => setPicked(e.target.value as ApiPlanId)} />
                  <SelectField id="billing-cycle" label="Chu kỳ" value={cycle}
                    options={[{ value: "monthly", label: "Theo tháng" },
                      { value: "annual", label: "Theo năm (trả trước 12 tháng)" }]}
                    onChange={(e) => setCycle(e.target.value as BillingCycleId)} />
                  {target === "teams" ? (
                    <InputField id="billing-seats" label="Số seat" type="number"
                      min={TEAMS_MIN_SEATS} max={TEAMS_MAX_SEATS} step={1} value={seatsText}
                      hint={`Từ ${TEAMS_MIN_SEATS} tới ${TEAMS_MAX_SEATS} seat.`}
                      onChange={(e) => { setSeatsTouched(true); setSeatsText(e.target.value); }}
                      onBlur={() => setSeatsText(String(seats))} />
                  ) : null}
                </div>
                <div>
                  <Button type="submit" variant="primary"
                    disabled={create.isPending || unavailable}>
                    {create.isPending ? "Đang tạo…" : "Tạo mã VietQR"}
                  </Button>
                </div>
              </form>
            ) : current === "enterprise" ? (
              <p className="ce-text-muted-sm">
                Gói Enterprise gia hạn theo hợp đồng, không qua trang này. Liên hệ người phụ trách
                hợp đồng của công ty để gia hạn hoặc đổi hạn mức.
              </p>
            ) : (
              <p className="ce-text-muted-sm">
                Gói hiện tại không tự gia hạn được. Cần Enterprise? Liên hệ qua trang Liên hệ.
              </p>
            )}
          </CardContent>
        </Card>
      ) : null}

      {history.length > 0 ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Lịch sử thanh toán</CardTitle>
          </CardHeader>
          <CardContent>
            <table className="ce-ops-table">
              <thead>
                <tr><th>Ngày tạo</th><th>Yêu cầu</th><th>Số tiền</th><th>Kỳ được cấp</th>
                  <th>Nội dung CK</th><th>Trạng thái</th><th>Ghi chú</th></tr>
              </thead>
              <tbody>
                {history.map((r) => (
                  <tr key={r.id}>
                    <td>{TIME_FMT.format(new Date(r.created_at))}</td>
                    <td>{requestTitle(r)} ({CYCLE_LABEL[r.cycle]})</td>
                    <td>{formatVnd(r.amount_vnd)}</td>
                    <td>{r.period_start && r.period_end
                      ? `${formatDate(r.period_start)} – ${formatDate(r.period_end)}` : "—"}</td>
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
