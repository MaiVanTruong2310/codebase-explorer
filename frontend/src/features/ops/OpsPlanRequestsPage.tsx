import { type FormEvent, useCallback, useEffect, useState } from "react";
import type { OpsPlanRequest, PlanRequestStatus } from "../../api/types";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, SelectField } from "../../components/ui/InputField";
import { KeyIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { OpsApiError, readOpsKey, saveOpsKey } from "../maintenance/maintenance";
import { PLAN_SUMMARY, formatVnd } from "../pricing/pricingData";

/**
 * Operator duyệt yêu cầu nâng gói trả bằng chuyển khoản VietQR (backend
 * billing/plan_requests.py, api/routers/ops.py). Đây là đường duy nhất để một workspace lên
 * gói cao hơn: owner chỉ tạo được yêu cầu.
 *
 * Trước khi duyệt, đối chiếu sao kê tài khoản nhận tiền: đúng số tiền và nội dung chuyển
 * khoản chứa mã `reference`. Mọi thao tác cần khoá Operator do backend kiểm tra (giống trang
 * Bảo trì); khoá chỉ giữ trong tab này.
 */

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
const CYCLE_LABEL = { monthly: "1 tháng", annual: "12 tháng" } as const;
type Filter = PlanRequestStatus | "all";

async function opsFetch<T>(key: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", "X-Ops-Key": key };
  if (init.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api/ops${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // giữ statusText
    }
    if (res.status === 404 && path.startsWith("/plan-requests?")) {
      detail = "Máy chủ chưa cấu hình khoá Operator (OPS_KEY_SHA256).";
    }
    throw new OpsApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

function errorText(error: unknown): string {
  if (error instanceof OpsApiError) {
    if (error.status === 401) return "Khoá Operator không đúng.";
    if (error.status === 429) return "Sai khoá quá nhiều lần. Thử lại sau ít phút.";
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

export function OpsPlanRequestsPage() {
  const [key, setKey] = useState(readOpsKey);
  const [keyInput, setKeyInput] = useState("");
  const [filter, setFilter] = useState<Filter>("pending");
  const [rows, setRows] = useState<OpsPlanRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (withKey: string, which: Filter) => {
    setBusy(true);
    try {
      const data = await opsFetch<OpsPlanRequest[]>(withKey, `/plan-requests?status=${which}`);
      setRows(data);
      setError(null);
    } catch (err) {
      setRows(null);
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) {
        saveOpsKey("");
        setKey("");
      }
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (key) void load(key, filter);
  }, [key, filter, load]);

  function handleKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = keyInput.trim();
    if (!value) return;
    saveOpsKey(value);
    setKey(value);
    setKeyInput("");
  }

  async function decide(req: OpsPlanRequest, action: "approve" | "reject") {
    const amount = formatVnd(req.amount_vnd);
    const question = action === "approve"
      ? `Xác nhận đã nhận ${amount} với nội dung ${req.reference}? Workspace ${req.tenant_name} `
        + `sẽ lên gói ${PLAN_SUMMARY[req.to_plan].name} ngay.`
      : `Từ chối yêu cầu ${req.reference} của ${req.tenant_name}?`;
    if (!window.confirm(question)) return;
    const note = window.prompt("Ghi chú cho khách (không bắt buộc):", "") ?? null;
    setBusy(true);
    try {
      await opsFetch<OpsPlanRequest>(key, `/plan-requests/${req.id}/${action}`, {
        method: "POST",
        body: JSON.stringify({ note: note?.trim() || null }),
      });
      if (action === "approve") {
        toast.success("Đã duyệt", `${req.tenant_name} đang dùng ${PLAN_SUMMARY[req.to_plan].name}.`);
      } else {
        toast.success("Đã từ chối", req.reference);
      }
      await load(key, filter);
    } catch (err) {
      setError(errorText(err));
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

      {!key ? (
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>Khoá Operator</CardTitle>
            <CardDescription>
              Backend kiểm tra khoá này cho mọi thao tác của Operator. Khoá chỉ giữ trong tab này
              và mất khi đóng tab.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="site-stack site-stack--sm" onSubmit={handleKey}>
              <InputField id="ops-key" label="Khoá" type="password" autoComplete="off"
                leftIcon={<KeyIcon size={16} />} value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)} />
              <div>
                <Button type="submit" variant="primary" disabled={!keyInput.trim()}>
                  Dùng khoá
                </Button>
              </div>
              {error ? <p role="alert" className="ce-text-sm">{error}</p> : null}
            </form>
          </CardContent>
        </Card>
      ) : (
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
                onClick={() => void load(key, filter)}>Tải lại</Button>
              <Button type="button" variant="ghost"
                onClick={() => { saveOpsKey(""); setKey(""); setRows(null); }}>Quên khoá</Button>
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
                        {PLAN_SUMMARY[r.from_plan].name} → {PLAN_SUMMARY[r.to_plan].name}
                        <div className="ce-text-muted-sm">
                          {CYCLE_LABEL[r.cycle]}{r.to_plan === "teams" ? `, ${r.seats} seat` : ""}
                          {" · đang dùng "}{PLAN_SUMMARY[r.tenant_plan].name}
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
