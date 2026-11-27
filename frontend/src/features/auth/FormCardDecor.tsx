import type { CSSProperties } from "react";
import { type FlakeStage, SnowflakeStage } from "../../components/ui/SnowflakeStage";

/**
 * Trang trí bên trong khung form đăng nhập / đăng ký, cùng nhịp với nền AuthBackdrop:
 * - thanh tiến độ ở mép trên (rãnh mờ + dải gradient + chấm sáng ở đầu), dài theo `progress`;
 * - bông tuyết lớn ở góc phải trên, mọc theo tiến độ (giai đoạn 2..4; giai đoạn thấp hơn
 *   trông như chấm tròn hay chân máy, không ra bông tuyết), đậm dần khi điền;
 * - lưới tam giác 60° ánh tím toả ra từ góc đó.
 * Khi `complete`: thanh đầy và sáng rực, bông tuyết đủ nhánh. Chỉ trang trí (aria-hidden).
 * Đặt làm phần tử con đầu tiên của Card có class `ce-form-decor-host`.
 */
export function FormCardDecor({
  progress = 0,
  complete = false,
}: {
  progress?: number;
  complete?: boolean;
}) {
  const ratio = complete ? 1 : Math.min(1, Math.max(0, Number.isFinite(progress) ? progress : 0));
  // Trống: 6 nhánh (giai đoạn 2); điền nửa: tách đôi một phần (3); đủ: như logo (4).
  const stage = Math.min(4, 2 + Math.floor(ratio * 2 + 0.001)) as FlakeStage;
  return (
    <div
      className={`ce-form-decor${complete ? " is-complete" : ""}`}
      aria-hidden="true"
      data-filled={ratio > 0 ? "true" : "false"}
      style={{ "--form-progress": ratio } as CSSProperties}
    >
      <span className="ce-form-decor-grid" />
      <span className="ce-form-decor-flake">
        <SnowflakeStage stage={stage} size={220} />
      </span>
      <span className="ce-form-decor-track">
        <span className="ce-form-decor-fill">
          <span className="ce-form-decor-spark" />
        </span>
      </span>
    </div>
  );
}
