import { useEffect, useState } from "react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/Card";
import { InputField, TextareaField } from "../../components/ui/InputField";
import { toast } from "../../components/ui/Toast";
import {
  type MaintenanceStatus,
  OpsApiError,
  opsMaintenanceApi,
} from "../maintenance/maintenance";
import { recordAudit } from "./auditLog";
import { useOpsAuth } from "./opsAuth";

const TIME_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "medium" });

/** Giá trị cho <input type="datetime-local"> (giờ máy) từ chuỗi ISO, và ngược lại. */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fromLocalInput(value: string): string | null {
  return value ? new Date(value).toISOString() : null;
}

function errorText(error: unknown): string {
  if (error instanceof OpsApiError) {
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

/**
 * Bật / tắt chế độ bảo trì của cả nền tảng (backend ops/maintenance.py). Khi bật, mọi người
 * dùng đang mở ứng dụng hoặc đăng nhập đều được chuyển sang trang bảo trì; khu Operator vẫn
 * dùng được để tắt.
 *
 * Backend kiểm tra phiên Operator (đã qua MFA) cho mọi thao tác ở đây.
 */
export function OpsMaintenancePage() {
  const expire = useOpsAuth((s) => s.expire);
  const [status, setStatus] = useState<MaintenanceStatus | null>(null);
  const [message, setMessage] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    setBusy(true);
    try {
      const s = await opsMaintenanceApi.get();
      setStatus(s);
      setMessage(s.message);
      setEndsAt(toLocalInput(s.ends_at));
      setError(null);
    } catch (err) {
      setStatus(null);
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) expire();
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function apply(enabled: boolean) {
    const question = enabled
      ? "Bật bảo trì? Mọi người dùng sẽ bị chuyển sang trang bảo trì và tạm không dùng được dịch vụ."
      : "Tắt bảo trì và mở lại dịch vụ cho mọi người?";
    if (!window.confirm(question)) return;
    setBusy(true);
    try {
      const s = await opsMaintenanceApi.set({
        enabled,
        message: message.trim() || null,
        ends_at: enabled ? fromLocalInput(endsAt) : null,
      });
      setStatus(s);
      setMessage(s.message);
      setEndsAt(toLocalInput(s.ends_at));
      setError(null);
      recordAudit(
        enabled ? "maintenance_on" : "maintenance_off",
        enabled ? `Bật bảo trì: ${s.message}` : "Tắt bảo trì",
      );
      if (enabled) toast.warn("Đã bật bảo trì", "Người dùng sẽ thấy trang bảo trì trong vài giây.");
      else toast.success("Đã tắt bảo trì");
    } catch (err) {
      setError(errorText(err));
      if (err instanceof OpsApiError && err.status === 401) expire();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Chế độ bảo trì</h1>
        <p className="ce-console-lead">
          Bật trước khi triển khai thay đổi lớn (migration, đổi pipeline). Khi bật, mọi API của
          người dùng trả 503 và giao diện chuyển sang trang bảo trì; khu Operator vẫn dùng được.
          Các máy chủ khác nhận trạng thái mới sau tối đa 5 giây.
        </p>
      </header>

      {(
        <Card variant="default" padding="md">
          <CardHeader>
            <CardTitle>
              Trạng thái{" "}
              {status ? (
                <Badge variant={status.enabled ? "warn" : "success"} size="sm">
                  {status.enabled ? "Đang bảo trì" : "Đang hoạt động"}
                </Badge>
              ) : null}
            </CardTitle>
            <CardDescription>
              {status?.updated_at
                ? `Cập nhật lần cuối: ${TIME_FMT.format(new Date(status.updated_at))}`
                : "Chưa từng bật bảo trì."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="site-stack site-stack--sm">
              <TextareaField
                id="maint-message"
                label="Thông báo cho người dùng"
                rows={3}
                maxLength={500}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
              />
              <div style={{ maxWidth: 280 }}>
                <InputField
                  id="maint-ends"
                  label="Dự kiến xong (không bắt buộc)"
                  type="datetime-local"
                  value={endsAt}
                  onChange={(e) => setEndsAt(e.target.value)}
                />
              </div>
              <p className="ce-text-muted-sm">
                Thời điểm dự kiến chỉ để hiển thị; bảo trì không tự tắt, phải bấm Tắt bảo trì.
              </p>
              {error ? (
                <p role="alert" className="ce-text-sm">
                  {error}
                </p>
              ) : null}
              <div className="site-cluster site-cluster--sm">
                {status?.enabled ? (
                  <>
                    <Button type="button" variant="primary" disabled={busy}
                      onClick={() => void apply(false)}>
                      Tắt bảo trì
                    </Button>
                    <Button type="button" variant="secondary" disabled={busy}
                      onClick={() => void apply(true)}>
                      Cập nhật thông báo
                    </Button>
                  </>
                ) : (
                  <Button type="button" variant="danger" disabled={busy || status === null}
                    onClick={() => void apply(true)}>
                    Bật bảo trì
                  </Button>
                )}
                <Button type="button" variant="ghost" disabled={busy}
                  onClick={() => void load()}>
                  Tải lại
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
