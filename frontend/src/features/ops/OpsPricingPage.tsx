import { useMemo, useState } from "react";
import { Button } from "../../components/ui/Button";
import { AlertCircleIcon, InfoIcon } from "../../components/ui/Icons";
import { toast } from "../../components/ui/Toast";
import { useAuthStore } from "../auth/authStore";
import { formatVnd } from "../pricing/pricingData";
import {
  PAID_PLANS,
  type PaidPlanId,
  type PriceTable,
  useLatestPrices,
  usePriceBook,
  validatePriceTable,
} from "../pricing/priceBook";
import { recordAudit } from "./auditLog";

const PLAN_NAME: Record<PaidPlanId, string> = { pro: "Pro", teams: "Teams (mỗi seat)" };
const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium", timeStyle: "short" });

function describeTable(t: PriceTable): string {
  return PAID_PLANS.map(
    (p) => `${p}: ${t[p].monthly}/${t[p].annual}`,
  ).join(", ");
}

/**
 * Sửa giá theo phiên bản: lưu nháp → phát hành (kèm lý do). Phiên bản mới chỉ áp dụng cho
 * khách đăng ký hoặc đổi gói sau thời điểm phát hành; workspace cũ giữ giá đang dùng.
 */
export function OpsPricingPage() {
  const latest = useLatestPrices();
  const versions = usePriceBook((s) => s.versions);
  const draft = usePriceBook((s) => s.draft);
  const saveDraft = usePriceBook((s) => s.saveDraft);
  const discardDraft = usePriceBook((s) => s.discardDraft);
  const publish = usePriceBook((s) => s.publish);
  const tenantPlans = useAuthStore((s) => s.tenantPlans);

  const [form, setForm] = useState<PriceTable>(() => draft ?? latest.prices);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const formError = validatePriceTable(form);
  const paidTenants = useMemo(
    () => Object.values(tenantPlans).filter((t) => t.plan === "pro" || t.plan === "teams").length,
    [tenantPlans],
  );

  function setField(plan: PaidPlanId, field: "monthly" | "annual", raw: string) {
    const value = Number(raw.replace(/\D/g, ""));
    setForm((f) => ({ ...f, [plan]: { ...f[plan], [field]: value } }));
  }

  function handleSave() {
    const r = saveDraft(form);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setError(null);
    recordAudit("price_draft_saved", `Lưu nháp giá (${describeTable(form)})`);
    toast.success("Đã lưu bản nháp", "Bản nháp chưa ảnh hưởng tới trang Bảng giá.");
  }

  function handlePublish() {
    const saved = saveDraft(form);
    if (!saved.ok) {
      setError(saved.error);
      return;
    }
    const r = publish(note);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setError(null);
    setNote("");
    recordAudit("price_published", `Phát hành giá v${r.version}: ${note.trim().slice(0, 120)}`);
    toast.success(`Đã phát hành v${r.version}`, "Trang Bảng giá dùng giá mới cho khách mới.");
  }

  function handleDiscard() {
    discardDraft();
    setForm(latest.prices);
    setError(null);
    recordAudit("price_draft_discarded", "Huỷ bản nháp giá");
  }

  const ordered = [...versions].sort((a, b) => b.version - a.version);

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
          Giá mới chỉ áp dụng cho workspace đăng ký hoặc đổi gói sau khi phát hành.{" "}
          {paidTenants} workspace trả phí hiện tại giữ nguyên giá đang dùng.
        </span>
      </p>

      <section className="ce-console-section">
        <div className="ce-console-section-head">
          <h2 className="ce-console-h2">{draft ? "Bản nháp" : "Tạo bản nháp"}</h2>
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
          <Button variant="secondary" onClick={handleSave} disabled={formError !== null}>
            Lưu nháp
          </Button>
          <Button onClick={handlePublish} disabled={formError !== null || note.trim().length < 3}>
            Phát hành v{latest.version + 1}
          </Button>
          {draft ? (
            <Button variant="ghost" onClick={handleDiscard}>
              Huỷ nháp
            </Button>
          ) : null}
        </div>
      </section>

      <section className="ce-console-section">
        <div className="ce-console-section-head">
          <h2 className="ce-console-h2">Lịch sử phiên bản</h2>
        </div>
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
              {ordered.map((v) => (
                <tr key={v.version}>
                  <td className="site-mono">
                    v{v.version}
                    {v.version === latest.version ? <span className="ce-ops-sub">đang áp dụng</span> : null}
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
