import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { BillingCycle, PlanId } from "../auth/authStore";
import { opsFetch } from "../maintenance/maintenance";
import { PRICING_TIERS } from "./pricingData";

/**
 * Bảng giá có phiên bản, lưu ở server (backend billing/pricing.py). Operator phát hành phiên
 * bản mới; trang /pricing và luồng đăng ký luôn đọc phiên bản mới nhất qua API, nên giá áp
 * dụng chung cho mọi người và không reset khi đổi trình duyệt.
 *
 * Trước đây bảng giá nằm trong localStorage nên mỗi trình duyệt một kiểu. Chỉ Pro và Teams có
 * giá tự phục vụ: Starter miễn phí, Enterprise báo giá riêng.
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

export const MIN_PRICE = 10_000;
export const MAX_PRICE = 100_000_000;
/** Mức giảm tối đa khi trả năm; phải khớp `MAX_ANNUAL_DISCOUNT_PCT` ở `billing/pricing.py`. */
export const MAX_ANNUAL_DISCOUNT_PCT = 50;
const PRICING_KEY = ["pricing"] as const;
const OPS_PRICING_KEY = ["ops", "pricing"] as const;

function tierPrice(id: PaidPlanId): PlanPrice {
  const tier = PRICING_TIERS.find((t) => t.id === id);
  return { monthly: tier?.monthlyPriceVnd ?? 0, annual: tier?.annualPriceVnd ?? 0 };
}

/** Giá mặc định đóng gói sẵn; dùng khi chưa tải được giá từ server (khớp backend v1). */
export const INITIAL_VERSION: PriceVersion = {
  version: 1,
  prices: { pro: tierPrice("pro"), teams: tierPrice("teams") },
  note: "Giá mặc định ban đầu",
  publishedAt: "2026-01-01T00:00:00.000Z",
};

interface ApiPriceVersion {
  version: number;
  prices: Record<string, { monthly: number; annual: number }>;
  note: string;
  published_at: string;
}

function fromApi(v: ApiPriceVersion): PriceVersion {
  return {
    version: v.version,
    prices: {
      pro: { ...INITIAL_VERSION.prices.pro, ...v.prices.pro },
      teams: { ...INITIAL_VERSION.prices.teams, ...v.prices.teams },
    },
    note: v.note,
    publishedAt: v.published_at,
  };
}

// Cache trong bộ nhớ để các hàm không phải hook (authStore, platformMetrics) đọc được giá đã
// tải. Cập nhật mỗi khi query giá thành công.
let latestCache: PriceVersion = INITIAL_VERSION;
const versionsCache = new Map<number, PriceVersion>([[1, INITIAL_VERSION]]);

function remember(versions: PriceVersion[]): void {
  for (const v of versions) versionsCache.set(v.version, v);
  const newest = versions.reduce((a, b) => (b.version > a.version ? b : a), latestCache);
  if (newest.version >= latestCache.version) latestCache = newest;
}

async function fetchLatest(): Promise<PriceVersion> {
  const res = await fetch("/api/pricing", { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const v = fromApi((await res.json()) as ApiPriceVersion);
  remember([v]);
  return v;
}

/** Hook: phiên bản giá mới nhất (trang /pricing, đăng ký). Chưa tải xong thì dùng giá mặc định. */
export function useLatestPrices(): PriceVersion {
  return useLatestPriceState().version;
}

/**
 * Như `useLatestPrices` nhưng báo thêm `ready`: false khi đang chờ giá từ server lần đầu. Trang
 * công khai dùng cờ này để không hiện giá mặc định đóng gói sẵn rồi nhảy sang giá thật. Gọi lỗi
 * thì `ready` vẫn true (lùi về giá mặc định) để trang không treo ở trạng thái chờ.
 */
export function useLatestPriceState(): { version: PriceVersion; ready: boolean } {
  const q = useQuery({ queryKey: PRICING_KEY, queryFn: fetchLatest, staleTime: 60_000 });
  return { version: q.data ?? latestCache, ready: q.data !== undefined || q.isError };
}

/** Phiên bản giá mới nhất đã tải (không phải hook); mặc định khi chưa tải. */
export function latestPriceVersion(): PriceVersion {
  return latestCache;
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

/** Tìm phiên bản theo số trong cache; không có thì dùng bản mới nhất đã tải. */
export function priceVersionOf(versionNumber: number | undefined): PriceVersion {
  if (versionNumber !== undefined && versionsCache.has(versionNumber)) {
    return versionsCache.get(versionNumber) as PriceVersion;
  }
  return latestCache;
}

/** Lỗi đầu tiên của bảng giá, hoặc null nếu hợp lệ (khớp backend billing/pricing.py). */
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
    if (annual * 100 < monthly * (100 - MAX_ANNUAL_DISCOUNT_PCT)) {
      const cut = Math.round((1 - annual / monthly) * 100);
      return `Giá năm của gói ${plan} giảm ${cut}% so với giá tháng, vượt mức tối đa ${MAX_ANNUAL_DISCOUNT_PCT}%. Kiểm tra lại số 0.`;
    }
  }
  return null;
}

// --- Operator: lịch sử và phát hành (phiên Operator qua cookie, backend kiểm tra) ---

/** Hook: toàn bộ lịch sử phiên bản giá cho Operator (mới nhất trước). */
export function useOpsPricingHistory() {
  return useQuery({
    queryKey: OPS_PRICING_KEY,
    queryFn: async () => {
      const body = await opsFetch<{ versions: ApiPriceVersion[] }>("/pricing");
      const versions = body.versions.map(fromApi);
      remember(versions);
      return versions;
    },
  });
}

/** Phát hành một phiên bản giá mới (Operator). */
export function usePublishPrice() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { prices: PriceTable; note: string }) =>
      opsFetch<ApiPriceVersion>("/pricing", { method: "POST", body: JSON.stringify(input) }),
    onSuccess: (v) => {
      remember([fromApi(v)]);
      void client.invalidateQueries({ queryKey: PRICING_KEY });
      void client.invalidateQueries({ queryKey: OPS_PRICING_KEY });
    },
  });
}
