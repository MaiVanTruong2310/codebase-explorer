import { useEffect, useId, useRef, useState } from "react";
import type { BillingCycle } from "../auth/authStore";
import { useLatestPrices } from "./priceBook";
import { formatVnd } from "./pricingData";

export interface SeatEstimatorProps {
  seats: number;
  cycle: BillingCycle;
  onSeatsChange: (nextSeats: number) => void;
}

const MIN_SEATS = 2;
const MAX_SEATS = 500;

function clampSeats(value: number): number {
  if (!Number.isFinite(value)) return MIN_SEATS;
  return Math.min(MAX_SEATS, Math.max(MIN_SEATS, Math.trunc(value)));
}

/** Bộ ước tính số seat (2..500) cho gói Teams với cơ chế kẹp giá trị an toàn không bao giờ NaN. */
export function SeatEstimator({ seats, cycle, onSeatsChange }: SeatEstimatorProps) {
  const inputId = useId();
  const safeSeats = clampSeats(seats);
  const [draft, setDraft] = useState<string>(String(safeSeats));
  const prevSafeSeatsRef = useRef<number>(safeSeats);
  const lastEmittedSeatsRef = useRef<number | null>(null);

  useEffect(() => {
    if (prevSafeSeatsRef.current === safeSeats) {
      return;
    }
    prevSafeSeatsRef.current = safeSeats;
    if (lastEmittedSeatsRef.current === safeSeats) {
      lastEmittedSeatsRef.current = null;
      return;
    }
    lastEmittedSeatsRef.current = null;
    setDraft(String(safeSeats));
  }, [safeSeats]);

  // Giá Teams lấy từ phiên bản bảng giá mới nhất (Operator có thể đổi).
  const teamsPrice = useLatestPrices().prices.teams;
  const unitPrice = cycle === "annual" ? teamsPrice.annual : teamsPrice.monthly;
  const totalMonthly = safeSeats * unitPrice;

  function emitSeats(nextClamped: number) {
    lastEmittedSeatsRef.current = nextClamped;
    onSeatsChange(nextClamped);
  }

  function applySteppedSeats(next: number) {
    const clamped = clampSeats(next);
    setDraft(String(clamped));
    emitSeats(clamped);
  }

  function handleInputChange(rawValue: string) {
    const cleaned = rawValue.replace(/[^\d-]/g, "");
    setDraft(cleaned);
    const trimmed = cleaned.trim();
    if (!trimmed || trimmed === "-") {
      emitSeats(MIN_SEATS);
      return;
    }
    const parsed = Number(trimmed);
    if (Number.isFinite(parsed)) {
      emitSeats(clampSeats(parsed));
    } else {
      emitSeats(MIN_SEATS);
    }
  }

  function handleInputBlur() {
    const trimmed = draft.trim();
    const parsed = trimmed ? Number(trimmed) : MIN_SEATS;
    const clamped = clampSeats(parsed);
    setDraft(String(clamped));
    emitSeats(clamped);
  }

  return (
    <div className="ce-seat-box">
      <label htmlFor={inputId} className="ce-label">
        Ước tính số seat (2 – 500)
      </label>
      <div className="ce-seat-controls">
        <button
          type="button"
          className="ce-seat-step"
          aria-label="Giảm số seat"
          disabled={safeSeats <= MIN_SEATS}
          onClick={() => applySteppedSeats(safeSeats - 1)}
        >
          -
        </button>
        <input
          id={inputId}
          type="number"
          min={MIN_SEATS}
          max={MAX_SEATS}
          inputMode="numeric"
          className="ce-seat-input"
          aria-label="Số lượng seat gói Teams"
          value={draft}
          onChange={(e) => handleInputChange(e.target.value)}
          onBlur={handleInputBlur}
        />
        <button
          type="button"
          className="ce-seat-step"
          aria-label="Tăng số seat"
          disabled={safeSeats >= MAX_SEATS}
          onClick={() => applySteppedSeats(safeSeats + 1)}
        >
          +
        </button>
      </div>
      <div className="site-mono ce-text-sm">
        Tổng: <strong>{formatVnd(totalMonthly)}</strong>/tháng ({safeSeats} seat)
      </div>
      {cycle === "annual" ? (
        <span className="ce-mkt-muted ce-text-xs">
          Thanh toán năm: <span className="site-mono">{formatVnd(totalMonthly * 12)}</span>/năm
        </span>
      ) : null}
    </div>
  );
}
