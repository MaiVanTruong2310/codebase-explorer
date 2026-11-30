import { useCallback, useEffect, useState } from "react";
import type { BillingPayee } from "../../api/types";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import { OpsApiError, opsFetch } from "../maintenance/maintenance";
import { useOpsAuth } from "./opsAuth";

/**
 * Tài khoản nhận tiền in trên mã VietQR khi khách nâng gói (backend billing/payee.py,
 * `/api/ops/billing-payee`). Chưa có tài khoản thì owner không tạo được yêu cầu nâng gói và
 * không có mã QR. Lưu ở DB nên có hiệu lực ngay, không cần sửa biến môi trường BILLING_*.
 * Backend kiểm tra BIN (6 số) và số tài khoản trước khi lưu.
 */

const EMPTY = { bank_bin: "", bank_name: "", account_no: "", account_name: "" };
const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

function errorText(error: unknown): string {
  if (error instanceof OpsApiError) return error.message;
  return "Không kết nối được máy chủ.";
}

export function BillingPayeeCard() {
  const expire = useOpsAuth((s) => s.expire);
  const [payee, setPayee] = useState<BillingPayee | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fail = useCallback((err: unknown) => {
    setError(errorText(err));
    if (err instanceof OpsApiError && err.status === 401) expire();
  }, [expire]);

  const apply = (data: BillingPayee) => {
    setPayee(data);
    setForm({ bank_bin: data.bank_bin, bank_name: data.bank_name,
      account_no: data.account_no, account_name: data.account_name });
    setEditing(!data.configured);
    setError(null);
  };

  useEffect(() => {
    opsFetch<BillingPayee>("/billing-payee").then(apply, fail);
  }, [fail]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      apply(await opsFetch<BillingPayee>("/billing-payee", {
        method: "PUT",
        body: JSON.stringify({
          bank_bin: form.bank_bin.trim(),
          account_no: form.account_no.replace(/\s+/g, ""),
          bank_name: form.bank_name.trim() || null,
          account_name: form.account_name.trim() || null,
        }),
      }));
      toast.success("Đã lưu tài khoản nhận tiền", "Khách tạo được mã VietQR ngay.");
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  async function clear() {
    const fallback = payee?.env_configured
      ? "Sẽ quay về tài khoản trong biến môi trường BILLING_*."
      : "Khách sẽ không tạo được yêu cầu nâng gói cho tới khi nhập lại.";
    if (!window.confirm(`Xoá tài khoản nhận tiền đã nhập? ${fallback}`)) return;
    setBusy(true);
    try {
      apply(await opsFetch<BillingPayee>("/billing-payee", { method: "DELETE" }));
      toast.success("Đã xoá tài khoản nhận tiền");
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  const set = (key: keyof typeof EMPTY) =>
    (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [key]: e.target.value }));

  return (
    <Card variant={payee && !payee.configured ? "accent" : "default"} padding="md">
      <CardHeader>
        <CardTitle>
          Tài khoản nhận tiền{" "}
          {payee ? (
            payee.configured ? (
              <Badge size="sm" variant="success">
                {payee.source === "env" ? "Từ biến môi trường" : "Đang dùng"}
              </Badge>
            ) : (
              <Badge size="sm" variant="danger">Chưa cấu hình</Badge>
            )
          ) : null}
        </CardTitle>
        <CardDescription>
          In trên mã VietQR khi khách nâng gói. Chưa có tài khoản thì khách không tạo được yêu
          cầu và không thấy mã QR. Mã QR của yêu cầu đang chờ dùng tài khoản mới ngay.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? <p role="alert" className="ce-text-sm">{error}</p> : null}
        {payee && !editing ? (
          <div className="site-stack site-stack--sm">
            <dl className="site-stack site-stack--sm" style={{ margin: 0 }}>
              <div><dt className="ce-label">Ngân hàng</dt>
                <dd>{payee.bank_name || "—"} (BIN <code>{payee.bank_bin}</code>)</dd></div>
              <div><dt className="ce-label">Số tài khoản</dt>
                <dd><code>{payee.account_no}</code></dd></div>
              <div><dt className="ce-label">Chủ tài khoản</dt>
                <dd>{payee.account_name || "—"}</dd></div>
              {payee.updated_at ? (
                <div><dt className="ce-label">Cập nhật</dt>
                  <dd>{TIME_FMT.format(new Date(payee.updated_at))}</dd></div>
              ) : null}
            </dl>
            <div className="site-cluster site-cluster--sm">
              <Button type="button" variant="secondary" size="sm" disabled={busy}
                onClick={() => setEditing(true)}>
                {payee.source === "env" ? "Nhập tài khoản khác" : "Sửa"}
              </Button>
              {payee.source === "settings" ? (
                <Button type="button" variant="ghost" size="sm" disabled={busy}
                  onClick={() => void clear()}>Xoá</Button>
              ) : null}
            </div>
          </div>
        ) : null}
        {payee && editing ? (
          <form className="site-stack site-stack--sm" onSubmit={(e) => void save(e)}>
            <div className="ce-profile-form-grid">
              <InputField id="payee-bin" label="BIN ngân hàng" required inputMode="numeric"
                pattern="\d{6}" maxLength={6} value={form.bank_bin} onChange={set("bank_bin")}
                hint="6 số theo danh sách ngân hàng NAPAS, ví dụ 970436 là Vietcombank." />
              <InputField id="payee-bank" label="Tên ngân hàng" maxLength={100}
                value={form.bank_name} onChange={set("bank_name")}
                hint="Chỉ để hiển thị cho khách." />
              <InputField id="payee-account" label="Số tài khoản" required maxLength={40}
                value={form.account_no} onChange={set("account_no")}
                hint="6–19 chữ hoặc số." />
              <InputField id="payee-name" label="Chủ tài khoản" maxLength={100}
                value={form.account_name} onChange={set("account_name")}
                hint="Chữ in hoa không dấu; chỉ để hiển thị." />
            </div>
            <div className="site-cluster site-cluster--sm">
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? "Đang lưu…" : "Lưu"}
              </Button>
              {payee.configured ? (
                <Button type="button" variant="ghost" disabled={busy}
                  onClick={() => apply(payee)}>Huỷ</Button>
              ) : null}
            </div>
          </form>
        ) : null}
      </CardContent>
    </Card>
  );
}
