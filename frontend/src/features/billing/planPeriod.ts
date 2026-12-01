import type { TenantPlan } from "../../api/types";

/**
 * Trạng thái kỳ hạn của gói (backend billing/period.py). Chỉ để hiển thị; backend tự đưa
 * workspace về Starter khi quá `renew_by`.
 * - none: gói không có kỳ hạn (Starter, Enterprise, hoặc gói có từ trước khi có kỳ hạn).
 * - active: còn hạn; expiring: còn từ EXPIRING_DAYS ngày trở xuống.
 * - grace: đã hết hạn, đang trong thời gian ân hạn trước `renew_by`.
 */
export type PeriodState = "none" | "active" | "expiring" | "grace";

export const EXPIRING_DAYS = 7;
const DAY_MS = 86_400_000;

export const DATE_FMT = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium" });

export interface PeriodInfo {
  state: PeriodState;
  /** Số ngày còn lại tới ngày hết hạn (âm nếu đã qua), làm tròn lên. */
  daysLeft: number | null;
  /** Số ngày còn lại tới hạn chót gia hạn. */
  graceDaysLeft: number | null;
}

export function periodInfo(plan: TenantPlan | undefined, now = Date.now()): PeriodInfo {
  if (!plan?.plan_expires_at) return { state: "none", daysLeft: null, graceDaysLeft: null };
  const daysLeft = Math.ceil((Date.parse(plan.plan_expires_at) - now) / DAY_MS);
  const graceDaysLeft = plan.renew_by
    ? Math.ceil((Date.parse(plan.renew_by) - now) / DAY_MS) : null;
  const state: PeriodState = daysLeft <= 0 ? "grace"
    : daysLeft <= EXPIRING_DAYS ? "expiring" : "active";
  return { state, daysLeft, graceDaysLeft };
}

export function formatDate(iso: string | null | undefined): string {
  return iso ? DATE_FMT.format(new Date(iso)) : "—";
}
