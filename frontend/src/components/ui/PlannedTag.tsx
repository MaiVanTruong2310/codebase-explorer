import { ClockIcon } from "./Icons";

/** Nhãn "Sắp có" cho tính năng nằm trong kế hoạch nhưng chưa có trong sản phẩm. */
export function PlannedTag({ label = "Sắp có" }: { label?: string }) {
  return (
    <span className="ce-planned-tag" title="Tính năng đang phát triển, chưa có trong sản phẩm">
      <ClockIcon size={11} />
      {label}
    </span>
  );
}
