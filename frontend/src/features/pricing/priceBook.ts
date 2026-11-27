import { create } from "zustand";
import type { BillingCycle, PlanId } from "../auth/authStore";
import { PRICING_TIERS } from "./pricingData";

/**
 * Bảng giá có phiên bản. Operator sửa bản nháp rồi phát hành thành phiên bản mới; trang
 * /pricing luôn đọc phiên bản mới nhất. Công ty đang dùng gói giữ giá của phiên bản lúc đăng
 * ký (grandfathering) cho tới khi tự đổi gói.
 *
 * Chỉ Pro và Teams có giá tự phục vụ: Starter miễn phí, Enterprise báo giá riêng.
 * Bản Beta lưu trên trình duyệt; khi có backend, bảng giá phải nằm ở server.
 */

export type PaidPlanId = Extract<PlanId, "pro" | "teams">;
export const PAID_PLANS: PaidPlanId[] = ["pro", "teams"];

export interface PlanPrice {
  /** Giá mỗi tháng khi trả theo tháng (Teams: mỗi seat). */
  monthly: number;
  /** Giá mỗi tháng khi trả theo năm (Teams: mỗi seat). */
  annual: number;
}

export type PriceTable = Record<PaidPlanId, PlanPrice>;

export interface PriceVersion {
  version: number;
  prices: PriceTable;
  note: string;
  publishedAt: string;
}

interface PriceBookData {
  versions: PriceVersion[];
  draft: PriceTable | null;
}

const KEY_PRICEBOOK = "ce.ops.pricebook";
export const MIN_PRICE = 10_000;
export const MAX_PRICE = 100_000_000;

function tierPrice(id: PaidPlanId): PlanPrice {
  const tier = PRICING_TIERS.find((t) => t.id === id);
  return { monthly: tier?.monthlyPriceVnd ?? 0, annual: tier?.annualPriceVnd ?? 0 };
}

const INITIAL_VERSION: PriceVersion = {
  version: 1,
  prices: { pro: tierPrice("pro"), teams: tierPrice("teams") },
  note: "Giá dự kiến ban đầu (theo kế hoạch §4.6)",
  publishedAt: "2026-01-01T00:00:00.000Z",
};

function isPrice(v: unknown): v is PlanPrice {
  return (
    typeof v === "object" &&
    v !== null &&
    Number.isFinite((v as PlanPrice).monthly) &&
    Number.isFinite((v as PlanPrice).annual)
  );
}

function isTable(v: unknown): v is PriceTable {
  return typeof v === "object" && v !== null && PAID_PLANS.every((p) => isPrice((v as PriceTable)[p]));
}

function readBook(): PriceBookData {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(KEY_PRICEBOOK) ?? "null") as
      | PriceBookData
      | null;
    if (
      parsed &&
      Array.isArray(parsed.versions) &&
      parsed.versions.length > 0 &&
      parsed.versions.every((v) => typeof v.version === "number" && isTable(v.prices)) &&
      (parsed.draft === null || isTable(parsed.draft))
    ) {
      return parsed;
    }
  } catch {
    // dữ liệu hỏng: dùng bản mặc định
  }
  return { versions: [INITIAL_VERSION], draft: null };
}

function writeBook(data: PriceBookData): void {
  try {
    window.localStorage.setItem(KEY_PRICEBOOK, JSON.stringify(data));
  } catch {
    // bỏ qua
  }
}

/** Lỗi đầu tiên của bảng giá, hoặc null nếu hợp lệ. */
export function validatePriceTable(table: PriceTable): string | null {
  for (const plan of PAID_PLANS) {
    const { monthly, annual } = table[plan];
    for (const value of [monthly, annual]) {
      if (!Number.isInteger(value) || value < MIN_PRICE || value > MAX_PRICE) {
        return `Giá gói ${plan} phải là số nguyên từ ${MIN_PRICE} đến ${MAX_PRICE}.`;
      }
    }
    if (annual > monthly) {
      return `Giá trả theo năm của gói ${plan} không được cao hơn giá theo tháng.`;
    }
  }
  return null;
}

interface PriceBookState extends PriceBookData {
  saveDraft: (table: PriceTable) => { ok: true } | { ok: false; error: string };
  discardDraft: () => void;
  publish: (note: string) => { ok: true; version: number } | { ok: false; error: string };
}

export const usePriceBook = create<PriceBookState>((set, get) => ({
  ...(typeof window === "undefined" ? { versions: [INITIAL_VERSION], draft: null } : readBook()),

  saveDraft: (table) => {
    const error = validatePriceTable(table);
    if (error) return { ok: false, error };
    const next = { versions: get().versions, draft: table };
    writeBook(next);
    set(next);
    return { ok: true };
  },

  discardDraft: () => {
    const next = { versions: get().versions, draft: null };
    writeBook(next);
    set(next);
  },

  publish: (note) => {
    const draft = get().draft;
    if (!draft) return { ok: false, error: "Chưa có bản nháp để phát hành." };
    const error = validatePriceTable(draft);
    if (error) return { ok: false, error };
    const trimmed = note.trim();
    if (trimmed.length < 3) return { ok: false, error: "Ghi lý do thay đổi giá (ít nhất 3 ký tự)." };
    const version = latestOf(get().versions).version + 1;
    const versions = [
      ...get().versions,
      { version, prices: draft, note: trimmed.slice(0, 200), publishedAt: new Date().toISOString() },
    ];
    const next = { versions, draft: null };
    writeBook(next);
    set(next);
    return { ok: true, version };
  },
}));

function latestOf(versions: PriceVersion[]): PriceVersion {
  return versions.reduce((a, b) => (b.version > a.version ? b : a), versions[0] ?? INITIAL_VERSION);
}

/** Phiên bản giá đang áp dụng cho khách mới. */
export function latestPriceVersion(): PriceVersion {
  return latestOf(usePriceBook.getState().versions);
}

/** Hook: phiên bản giá mới nhất (dùng ở trang /pricing). */
export function useLatestPrices(): PriceVersion {
  return latestOf(usePriceBook((s) => s.versions));
}

/** Giá mỗi tháng của một gói theo phiên bản; null nếu gói không có giá tự phục vụ. */
export function unitPriceOf(
  version: PriceVersion,
  plan: PlanId,
  cycle: BillingCycle,
): number | null {
  if (plan === "starter") return 0;
  if (plan === "enterprise") return null;
  const price = version.prices[plan];
  return cycle === "annual" ? price.annual : price.monthly;
}

/** Tìm phiên bản theo số; không có thì dùng bản mới nhất. */
export function priceVersionOf(versionNumber: number | undefined): PriceVersion {
  const versions = usePriceBook.getState().versions;
  return versions.find((v) => v.version === versionNumber) ?? latestOf(versions);
}
