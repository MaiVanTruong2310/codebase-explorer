import { useCallback, useEffect, useRef, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { OpsApiError, opsFetch } from "../maintenance/maintenance";
import { useOpsAuth } from "./opsAuth";

/**
 * Yêu cầu tư vấn gửi từ trang Liên hệ (backend api/routers/contact.py, ops_companies.py).
 * Enterprise không tự đăng ký: Operator liên hệ khách, ký hợp đồng ngoài hệ thống rồi tạo công
 * ty ở trang "Công ty Enterprise".
 */

type LeadStatus = "new" | "contacted" | "closed";
type Filter = LeadStatus | "all";

interface Lead {
  id: string;
  topic: string;
  name: string;
  email: string;
  company: string | null;
  size: string | null;
  message: string;
  status: LeadStatus;
  operator_note: string | null;
  created_at: string;
}

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
const STATUS_LABEL: Record<LeadStatus, string> = {
  new: "Mới",
  contacted: "Đã liên hệ",
  closed: "Đã đóng",
};

function errorText(error: unknown): string {
  return error instanceof OpsApiError ? error.message : "Không kết nối được máy chủ.";
}

export function OpsLeadsPage() {
  const expire = useOpsAuth((s) => s.expire);
  const [filter, setFilter] = useState<Filter>("new");
  const [rows, setRows] = useState<Lead[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Đổi bộ lọc nhanh: huỷ request cũ để kết quả của bộ lọc trước không ghi đè bộ lọc hiện tại.
  const inflight = useRef<AbortController | null>(null);

  const load = useCallback(
    async (which: Filter) => {
      inflight.current?.abort();
      const ctrl = new AbortController();
      inflight.current = ctrl;
      setBusy(true);
      try {
        const data = await opsFetch<Lead[]>(`/leads?status=${which}`, { signal: ctrl.signal });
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
    },
    [expire],
  );

  useEffect(() => {
    void load(filter);
    return () => inflight.current?.abort();
  }, [filter, load]);

  async function update(lead: Lead, status: LeadStatus) {
    let note: string | undefined;
    if (status !== "new") {
      const answer = window.prompt("Ghi chú (không bắt buộc):", lead.operator_note ?? "");
      if (answer === null) return; // bấm Huỷ: dừng hẳn, không gửi PATCH
      note = answer;
    }
    setBusy(true);
    try {
      await opsFetch<Lead>(`/leads/${lead.id}`, {
        method: "PATCH",
        body: JSON.stringify(note === undefined ? { status } : { status, operator_note: note }),
      });
      toast.success("Đã cập nhật", `${lead.name}: ${STATUS_LABEL[status]}`);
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
        <h1 className="ce-console-h1">Yêu cầu tư vấn</h1>
        <p className="ce-console-lead">
          Khách gửi từ trang Liên hệ. Liên hệ khách qua email trong yêu cầu; khi đã có hợp đồng thì
          tạo công ty ở trang Công ty Enterprise.
        </p>
      </header>

      <Card variant="default" padding="md">
        <CardHeader>
          <div className="site-cluster site-cluster--sm" style={{ alignItems: "flex-end" }}>
            <div style={{ minWidth: 200 }}>
              <SelectField
                id="ops-lead-filter"
                label="Trạng thái"
                value={filter}
                options={[
                  { value: "new", label: "Mới" },
                  { value: "contacted", label: "Đã liên hệ" },
                  { value: "closed", label: "Đã đóng" },
                  { value: "all", label: "Tất cả" },
                ]}
                onChange={(e) => setFilter(e.target.value as Filter)}
              />
            </div>
            <Button type="button" variant="ghost" disabled={busy} onClick={() => void load(filter)}>
              Tải lại
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {error ? (
            <p role="alert" className="ce-text-sm">
              {error}
            </p>
          ) : null}
          {rows && rows.length === 0 ? <p className="ce-text-muted-sm">Không có yêu cầu nào.</p> : null}
          {rows && rows.length > 0 ? (
            <table className="ce-ops-table">
              <thead>
                <tr>
                  <th>Ngày gửi</th>
                  <th>Người gửi</th>
                  <th>Nội dung</th>
                  <th>Trạng thái</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => (
                  <tr key={l.id}>
                    <td>{TIME_FMT.format(new Date(l.created_at))}</td>
                    <td>
                      <strong>{l.name}</strong>
                      <div className="ce-text-muted-sm">{l.email}</div>
                      <div className="ce-text-muted-sm">
                        {l.company ?? "—"}
                        {l.size ? ` · ${l.size}` : ""}
                      </div>
                    </td>
                    <td>
                      <Badge size="sm" variant="neutral">
                        {l.topic}
                      </Badge>
                      <div style={{ whiteSpace: "pre-wrap", maxWidth: 420 }}>{l.message}</div>
                    </td>
                    <td>
                      <Badge size="sm" variant={l.status === "new" ? "warn" : l.status === "contacted" ? "success" : "neutral"}>
                        {STATUS_LABEL[l.status]}
                      </Badge>
                      {l.operator_note ? <div className="ce-text-muted-sm">{l.operator_note}</div> : null}
                    </td>
                    <td>
                      <div className="site-cluster site-cluster--sm">
                        {l.status !== "contacted" ? (
                          <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={() => void update(l, "contacted")}>
                            Đã liên hệ
                          </Button>
                        ) : null}
                        {l.status !== "closed" ? (
                          <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => void update(l, "closed")}>
                            Đóng
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
