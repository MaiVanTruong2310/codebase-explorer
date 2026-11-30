import { type FormEvent, useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { AlertCircleIcon, InfoIcon, KeyIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { readOpsKey, saveOpsKey } from "../maintenance/maintenance";
import { formatVnd } from "../pricing/pricingData";
import {
  OpsPricingError,
  PAID_PLANS,
  type PaidPlanId,
  type PriceTable,
  useLatestPrices,
  useOpsPricingHistory,
  usePublishPrice,
  validatePriceTable,
} from "../pricing/priceBook";
import { recordAudit } from "./auditLog";

const PLAN_NAME: Record<PaidPlanId, string> = { pro: "Pro", teams: "Teams (mỗi seat)" };
const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium", timeStyle: "short" });

function errorText(error: unknown): string {
  if (error instanceof OpsPricingError) {
    if (error.status === 401) return "Khoá Operator không đúng.";
    if (error.status === 429) return "Sai khoá quá nhiều lần. Thử lại sau ít phút.";
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

/**
 * Sửa giá theo phiên bản, lưu ở server (backend billing/pricing.py). Phát hành cần khoá
 * Operator (như trang Bảo trì). Phiên bản mới chỉ áp cho khách đăng ký hoặc nâng gói sau thời
 * điểm phát hành; workspace đã nâng gói giữ số tiền đã chốt.
 */
export function OpsPricingPage() {
  const [key, setKey] = useState(readOpsKey);
  const [keyInput, setKeyInput] = useState("");

  const latest = useLatestPrices();
  const history = useOpsPricingHistory(key);
  const publish = usePublishPrice(key);

  const [form, setForm] = useState<PriceTable>(latest.prices);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  // Nạp form theo giá mới nhất khi tải xong, nhưng không ghi đè khi người dùng đang sửa.
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (!touched) setForm(latest.prices);
  }, [latest, touched]);

  // Khoá sai thì xoá khỏi tab để hiện lại ô nhập.
  useEffect(() => {
    if (history.error instanceof OpsPricingError && history.error.status === 401) {
      saveOpsKey("");
      setKey("");
    }
  }, [history.error]);

  const formError = validatePriceTable(form);

  function setField(plan: PaidPlanId, field: "monthly" | "annual", raw: string) {
    setTouched(true);
    const value = Number(raw.replace(/\D/g, ""));
    setForm((f) => ({ ...f, [plan]: { ...f[plan], [field]: value } }));
  }

  function handleKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = keyInput.trim();
    if (!value) return;
    saveOpsKey(value);
    setKey(value);
    setKeyInput("");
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
        onError: (err) => setError(errorText(err)),
      },
    );
  }

  if (!key) {
    return (
      <div className="ce-console-page">
        <header className="ce-console-hero">
          <h1 className="ce-console-h1">Bảng giá</h1>
          <p className="ce-console-lead">
            Xem và phát hành giá cần khoá Operator do backend kiểm tra (tạo bằng{" "}
            <code>python -m explorer.cli ops-key</code>). Khoá chỉ giữ trong tab này.
          </p>
        </header>
        <form className="ce-ops-field" onSubmit={handleKey} style={{ maxWidth: 420 }}>
          <span>Khoá Operator</span>
          <input type="password" autoComplete="off" value={keyInput}
            onChange={(e) => setKeyInput(e.target.value)} placeholder="Khoá Operator" />
          <div style={{ marginTop: 8 }}>
            <Button type="submit" variant="primary" disabled={!keyInput.trim()}>
              <KeyIcon size={15} /> Dùng khoá
            </Button>
          </div>
        </form>
      </div>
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
          <Button variant="ghost" onClick={() => { saveOpsKey(""); setKey(""); }}>
            Quên khoá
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
