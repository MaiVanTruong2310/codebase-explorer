import { useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { AlertCircleIcon, InfoIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { OpsApiError } from "../maintenance/maintenance";
import { formatVnd } from "../pricing/pricingData";
import {
  PAID_PLANS,
  type PaidPlanId,
  type PriceTable,
  useLatestPrices,
  useOpsPricingHistory,
  usePublishPrice,
  validatePriceTable,
} from "../pricing/priceBook";
import { recordAudit } from "./auditLog";
import { useOpsAuth } from "./opsAuth";

const PLAN_NAME: Record<PaidPlanId, string> = { pro: "Pro", teams: "Teams (mỗi seat)" };
const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium", timeStyle: "short" });

function errorText(error: unknown): string {
  if (error instanceof OpsApiError) return error.message;
  return "Không kết nối được máy chủ.";
}

/**
 * Sửa giá theo phiên bản, lưu ở server (backend billing/pricing.py). Backend kiểm tra phiên
 * Operator (đã qua MFA) cho thao tác phát hành. Phiên bản mới chỉ áp cho khách đăng ký hoặc
 * nâng gói sau thời điểm phát hành; workspace đã nâng gói giữ số tiền đã chốt.
 */
export function OpsPricingPage() {
  const expire = useOpsAuth((s) => s.expire);
  const latest = useLatestPrices();
  const history = useOpsPricingHistory();
  const publish = usePublishPrice();

  const [form, setForm] = useState<PriceTable>(latest.prices);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  // Nạp form theo giá mới nhất khi tải xong, nhưng không ghi đè khi người dùng đang sửa.
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (!touched) setForm(latest.prices);
  }, [latest, touched]);

  // Phiên Operator hết hạn (401) thì về trang đăng nhập Operator.
  useEffect(() => {
    if (history.error instanceof OpsApiError && history.error.status === 401) expire();
  }, [history.error, expire]);

  const formError = validatePriceTable(form);

  function setField(plan: PaidPlanId, field: "monthly" | "annual", raw: string) {
    setTouched(true);
    const value = Number(raw.replace(/\D/g, ""));
    setForm((f) => ({ ...f, [plan]: { ...f[plan], [field]: value } }));
  }

  function handlePublish() {
    if (formError) {
      setError(formError);
      return;
    }
    publish.mutate(
      { prices: form, note: note.trim() },
      {
        onSuccess: (v) => {
          setError(null);
          setNote("");
          setTouched(false);
          recordAudit("price_published",
            `Phát hành giá v${v.version}: ${note.trim().slice(0, 120)}`);
          toast.success(`Đã phát hành v${v.version}`,
            "Trang Bảng giá dùng giá mới cho khách mới.");
        },
        onError: (err) => {
          setError(errorText(err));
          if (err instanceof OpsApiError && err.status === 401) expire();
        },
      },
    );
  }

  const versions = history.data ?? [];

  return (
    <div className="ce-console-page">
      <header className="ce-console-hero">
        <h1 className="ce-console-h1">Bảng giá</h1>
        <p className="ce-console-lead">
          Đang áp dụng <strong className="site-mono">v{latest.version}</strong>. Starter luôn miễn
          phí, Enterprise báo giá riêng nên không sửa ở đây.
        </p>
      </header>

      <p className="ce-ops-note">
        <InfoIcon size={16} />
        <span>
          Giá lưu ở server và áp dụng cho khách đăng ký hoặc nâng gói sau khi phát hành. Workspace
          đã nâng gói giữ số tiền đã chốt.
        </span>
      </p>

      <section className="ce-console-section">
        <div className="ce-console-section-head">
          <h2 className="ce-console-h2">Phát hành phiên bản mới</h2>
        </div>
        <div className="ce-ops-price-grid">
          <span />
          <span className="ce-ops-price-head">Trả theo tháng (đ/tháng)</span>
          <span className="ce-ops-price-head">Trả theo năm (đ/tháng)</span>
          {PAID_PLANS.map((plan) => (
            <div key={plan} className="ce-ops-price-row">
              <span className="ce-ops-price-plan">{PLAN_NAME[plan]}</span>
              {(["monthly", "annual"] as const).map((field) => (
                <label key={field} className="ce-ops-price-input">
                  <span className="sr-only">
                    {PLAN_NAME[plan]} {field === "monthly" ? "theo tháng" : "theo năm"}
                  </span>
                  <input
                    inputMode="numeric"
                    value={form[plan][field] ? String(form[plan][field]) : ""}
                    onChange={(e) => setField(plan, field, e.target.value)}
                  />
                  <span className="ce-ops-sub site-mono">
                    hiện tại {formatVnd(latest.prices[plan][field])}
                  </span>
                </label>
              ))}
            </div>
          ))}
        </div>

        <label className="ce-ops-field">
          <span>Lý do thay đổi (ghi vào lịch sử và nhật ký)</span>
          <input
            value={note}
            maxLength={200}
            placeholder="Ví dụ: điều chỉnh giá Teams theo chi phí hạ tầng Q1"
            onChange={(e) => setNote(e.target.value)}
          />
        </label>

        {error || formError ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            {error ?? formError}
          </p>
        ) : null}

        <div className="ce-ops-actions">
          <Button
            onClick={handlePublish}
            disabled={formError !== null || note.trim().length < 3 || publish.isPending}
          >
            {publish.isPending ? "Đang phát hành…" : `Phát hành v${latest.version + 1}`}
          </Button>
          <Button
            variant="ghost"
            onClick={() => {
              setForm(latest.prices);
              setTouched(false);
              setError(null);
            }}
          >
            Đặt lại theo giá hiện tại
          </Button>
        </div>
      </section>

      <section className="ce-console-section">
        <div className="ce-console-section-head">
          <h2 className="ce-console-h2">Lịch sử phiên bản</h2>
        </div>
        {history.error ? (
          <p className="ce-ops-alert" role="alert">
            <AlertCircleIcon size={16} />
            {errorText(history.error)}
          </p>
        ) : null}
        <div className="ce-ops-table-wrap">
          <table className="ce-ops-table">
            <thead>
              <tr>
                <th scope="col">Phiên bản</th>
                <th scope="col">Phát hành</th>
                <th scope="col" className="is-num">Pro (tháng / năm)</th>
                <th scope="col" className="is-num">Teams (tháng / năm)</th>
                <th scope="col">Lý do</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => (
                <tr key={v.version}>
                  <td className="site-mono">
                    v{v.version}
                    {v.version === latest.version ? (
                      <span className="ce-ops-sub">đang áp dụng</span>
                    ) : null}
                  </td>
                  <td>{DATE_FMT.format(new Date(v.publishedAt))}</td>
                  <td className="is-num site-mono">
                    {formatVnd(v.prices.pro.monthly)} / {formatVnd(v.prices.pro.annual)}
                  </td>
                  <td className="is-num site-mono">
                    {formatVnd(v.prices.teams.monthly)} / {formatVnd(v.prices.teams.annual)}
                  </td>
                  <td>{v.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
