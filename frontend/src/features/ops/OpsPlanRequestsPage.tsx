import { useCallback, useEffect, useRef, useState } from "react";
import type { OpsPlanRequest, PlanRequestStatus } from "../../api/types";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { OpsApiError, opsFetch } from "../maintenance/maintenance";
import { PLAN_SUMMARY, formatVnd } from "../pricing/pricingData";
import { BillingPayeeCard } from "./BillingPayeeCard";
import { useOpsAuth } from "./opsAuth";

/**
 * Operator duyệt yêu cầu nâng gói trả bằng chuyển khoản VietQR (backend
 * billing/plan_requests.py, api/routers/ops.py). Đây là đường duy nhất để một workspace lên
 * gói cao hơn: owner chỉ tạo được yêu cầu.
 *
 * Trước khi duyệt, đối chiếu sao kê tài khoản nhận tiền: đúng số tiền và nội dung chuyển
 * khoản chứa mã `reference`. Backend kiểm tra phiên Operator (đã qua MFA) cho mọi thao tác.
 */

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
const CYCLE_LABEL = { monthly: "1 tháng", annual: "12 tháng" } as const;
type Filter = PlanRequestStatus | "all";

function errorText(error: unknown): string {
  if (error instanceof OpsApiError) return error.message;
  return "Không kết nối được máy chủ.";
}

export function OpsPlanRequestsPage() {
  const expire = useOpsAuth((s) => s.expire);
  const [filter, setFilter] = useState<Filter>("pending");
  const [rows, setRows] = useState<OpsPlanRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Đổi bộ lọc nhanh: huỷ request cũ để kết quả của bộ lọc trước không ghi đè bộ lọc hiện tại.
  const inflight = useRef<AbortController | null>(null);

  const load = useCallback(async (which: Filter) => {
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setBusy(true);
    try {
      const data = await opsFetch<OpsPlanRequest[]>(`/plan-requests?status=${which}`, {
        signal: ctrl.signal,
      });
      setRows(data);
      setError(null);
    } catch (err) {
      if (ctrl.signal.aborted) return; // đã có request mới hơn, nó tự quản trạng thái
      setRows(null);
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) expire();
    } finally {
      if (!ctrl.signal.aborted) setBusy(false);
    }
  }, [expire]);

  useEffect(() => {
    void load(filter);
    return () => inflight.current?.abort();
  }, [filter, load]);

  async function decide(req: OpsPlanRequest, action: "approve" | "reject") {
    const amount = formatVnd(req.amount_vnd);
    const question = action === "approve"
      ? `Xác nhận đã nhận ${amount} với nội dung ${req.reference}? Workspace ${req.tenant_name} `
        + (req.kind === "renewal"
          ? `được gia hạn ${PLAN_SUMMARY[req.to_plan].name} thêm ${CYCLE_LABEL[req.cycle]}.`
          : `sẽ lên gói ${PLAN_SUMMARY[req.to_plan].name} ngay.`)
      : `Từ chối yêu cầu ${req.reference} của ${req.tenant_name}?`;
    if (!window.confirm(question)) return;
    // Bấm Cancel ở ô ghi chú (prompt trả null) là huỷ cả thao tác, không duyệt hay từ chối mà
    // thiếu ghi chú. Muốn bỏ trống ghi chú thì để ô trống rồi bấm OK.
    const note = window.prompt("Ghi chú cho khách (không bắt buộc, để trống rồi bấm OK):", "");
    if (note === null) return;
    setBusy(true);
    try {
      await opsFetch<OpsPlanRequest>(`/plan-requests/${req.id}/${action}`, {
        method: "POST",
        body: JSON.stringify({ note: note.trim() || null }),
      });
      if (action === "approve") {
        toast.success("Đã duyệt", `${req.tenant_name} đang dùng ${PLAN_SUMMARY[req.to_plan].name}.`);
      } else {
        toast.success("Đã từ chối", req.reference);
      }
      await load(filter);
    } catch (err) {
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) expire();
      setBusy(false);
    }
  }

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Duyệt nâng gói</h1>
        <p className="ce-console-lead">
          Khách chuyển khoản theo mã VietQR. Chỉ duyệt sau khi sao kê có khoản đúng số tiền và
          nội dung chứa mã yêu cầu. Duyệt sẽ đổi gói của workspace ngay và ghi nhật ký.
        </p>
      </header>

      <BillingPayeeCard />

      {(
        <Card variant="default" padding="md">
          <CardHeader>
            <div className="site-cluster site-cluster--sm" style={{ alignItems: "flex-end" }}>
              <div style={{ minWidth: 200 }}>
                <SelectField id="ops-pr-filter" label="Trạng thái" value={filter}
                  options={[
                    { value: "pending", label: "Chờ duyệt" },
                    { value: "approved", label: "Đã duyệt" },
                    { value: "rejected", label: "Đã từ chối" },
                    { value: "cancelled", label: "Khách đã huỷ" },
                    { value: "all", label: "Tất cả" },
                  ]}
                  onChange={(e) => setFilter(e.target.value as Filter)} />
              </div>
              <Button type="button" variant="ghost" disabled={busy}
                onClick={() => void load(filter)}>Tải lại</Button>
            </div>
          </CardHeader>
          <CardContent>
            {error ? <p role="alert" className="ce-text-sm">{error}</p> : null}
            {rows && rows.length === 0 ? (
              <p className="ce-text-muted-sm">Không có yêu cầu nào.</p>
            ) : null}
            {rows && rows.length > 0 ? (
              <table className="ce-ops-table">
                <thead>
                  <tr>
                    <th>Ngày tạo</th><th>Workspace</th><th>Gói</th><th>Số tiền</th>
                    <th>Nội dung CK</th><th>Trạng thái</th><th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td>{TIME_FMT.format(new Date(r.created_at))}</td>
                      <td>
                        <strong>{r.tenant_name}</strong> <span className="ce-text-muted-sm">
                          @{r.tenant_slug}</span>
                        <div className="ce-text-muted-sm">{r.requested_by_email ?? "—"}</div>
                      </td>
                      <td>
                        {r.kind === "renewal"
                          ? `Gia hạn ${PLAN_SUMMARY[r.to_plan].name}`
                          : `${PLAN_SUMMARY[r.from_plan].name} → ${PLAN_SUMMARY[r.to_plan].name}`}
                        <div className="ce-text-muted-sm">
                          {CYCLE_LABEL[r.cycle]}{r.to_plan === "teams" ? `, ${r.seats} seat` : ""}
                          {" · đang dùng "}{PLAN_SUMMARY[r.tenant_plan].name}
                          {r.period_end ? ` · kỳ tới ${TIME_FMT.format(new Date(r.period_end))}`
                            : ""}
                        </div>
                      </td>
                      <td><strong>{formatVnd(r.amount_vnd)}</strong></td>
                      <td><code>{r.reference}</code></td>
                      <td>
                        <Badge size="sm" variant={r.status === "pending" ? "warn"
                          : r.status === "approved" ? "success"
                            : r.status === "rejected" ? "danger" : "neutral"}>
                          {r.status}
                        </Badge>
                        {r.operator_note ? (
                          <div className="ce-text-muted-sm">{r.operator_note}</div>
                        ) : null}
                      </td>
                      <td>
                        {r.status === "pending" ? (
                          <div className="site-cluster site-cluster--sm">
                            <Button type="button" variant="primary" size="sm" disabled={busy}
                              onClick={() => void decide(r, "approve")}>Duyệt</Button>
                            <Button type="button" variant="danger" size="sm" disabled={busy}
                              onClick={() => void decide(r, "reject")}>Từ chối</Button>
                          </div>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : null}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
