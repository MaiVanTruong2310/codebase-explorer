"""Bảng giá có phiên bản, lưu ở server (bảng `platform_settings`, dòng `pricing`).

Trước đây bảng giá chỉ nằm trong localStorage của trình duyệt Operator, nên giá phát hành
không bền và không áp dụng chung cho mọi người. Nay lưu ở server:

- Chỉ gói Pro và Teams có giá tự phục vụ (Starter miễn phí, Enterprise báo giá riêng).
- Mỗi lần Operator phát hành tạo một phiên bản mới; phiên bản mới nhất áp cho khách đăng ký
  hoặc nâng gói sau đó. Workspace đã nâng gói giữ số tiền đã chốt ở `plan_requests.amount_vnd`.
- `latest_price_table` trả bảng giá đang áp dụng cho `core/plans.py::upgrade_amount_vnd`, nên
  số tiền trên mã VietQR dùng đúng giá Operator đã phát hành.

Phiên bản đầu (khi chưa phát hành lần nào) lấy từ `core/plans.py::PAID_PLAN_PRICES_VND`, nên
giá mặc định vẫn là một nguồn duy nhất và khớp trang Bảng giá (`pricingData.ts`, có test).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..auth.audit import record
from ..core.plans import PAID_PLAN_PRICES_VND, BillingCycle
from ..store.models import PlatformSetting

KEY = "pricing"
PAID_PLANS: tuple[str, ...] = ("pro", "teams")
CYCLES: tuple[BillingCycle, ...] = ("monthly", "annual")

# Giới hạn vệ sinh (phải khớp `MIN_PRICE`/`MAX_PRICE` ở `frontend/.../priceBook.ts`).
MIN_PRICE = 10_000
MAX_PRICE = 100_000_000
# Giá trả năm thấp nhất so với giá tháng. Chặn nhập thiếu một số 0 (ví dụ 50.000 thay vì 500.000)
# làm trang Bảng giá hiện mức giảm vô lý; phải khớp `MAX_ANNUAL_DISCOUNT_PCT` ở `priceBook.ts`.
MAX_ANNUAL_DISCOUNT_PCT = 50
MAX_NOTE = 200
# Giữ tối đa ngần này phiên bản gần nhất để lịch sử không phình vô hạn.
MAX_VERSIONS = 100

# Giá mỗi tháng theo gói và chu kỳ, ví dụ {"pro": {"monthly": 390000, "annual": 312000}, ...}.
PriceTable = dict[str, dict[str, int]]


class PricingError(Exception):
    """Lỗi nghiệp vụ; `code` ổn định cho giao diện, `status` là mã HTTP."""

    def __init__(self, message: str, code: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _default_table() -> PriceTable:
    table: PriceTable = {}
    for plan in PAID_PLANS:
        row = PAID_PLAN_PRICES_VND[plan]  # type: ignore[index]
        table[plan] = {"monthly": row["monthly"], "annual": row["annual"]}
    return table


def _default_version() -> dict[str, Any]:
    return {"version": 1, "prices": _default_table(),
            "note": "Giá mặc định ban đầu (core/plans.py)",
            "published_at": "2026-01-01T00:00:00+00:00"}


def _valid_table(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    for plan in PAID_PLANS:
        row = value.get(plan)
        if not isinstance(row, dict):
            return False
        for cycle in CYCLES:
            v = row.get(cycle)
            if not isinstance(v, int) or isinstance(v, bool):
                return False
    return True


def _valid_version(value: Any) -> bool:
    return (isinstance(value, dict) and isinstance(value.get("version"), int)
            and not isinstance(value.get("version"), bool) and _valid_table(value.get("prices")))


def read_versions(db: Session) -> list[dict[str, Any]]:
    """Mọi phiên bản đã phát hành, cũ nhất trước. Chưa phát hành lần nào hoặc dữ liệu hỏng thì
    trả về phiên bản mặc định (không ghi gì vào DB)."""
    row = db.get(PlatformSetting, KEY)
    raw = (row.value or {}).get("versions") if row is not None else None
    if isinstance(raw, list) and raw and all(_valid_version(v) for v in raw):
        return sorted(raw, key=lambda v: int(v["version"]))
    return [_default_version()]


def latest_version(db: Session) -> dict[str, Any]:
    return read_versions(db)[-1]


def latest_price_table(db: Session) -> PriceTable:
    """Bảng giá đang áp dụng, cho `upgrade_amount_vnd`. Luôn đủ `pro` và `teams`: thiếu gói
    nào (dữ liệu cũ) thì bù bằng giá mặc định."""
    prices = latest_version(db)["prices"]
    table = _default_table()
    for plan in PAID_PLANS:
        row = prices.get(plan)
        if isinstance(row, dict):
            for cycle in CYCLES:
                if isinstance(row.get(cycle), int) and not isinstance(row[cycle], bool):
                    table[plan][cycle] = int(row[cycle])
    return table


def validate_table(table: Any) -> PriceTable:
    """Chuẩn hoá và kiểm tra bảng giá người dùng gửi lên; ném PricingError nếu sai."""
    if not isinstance(table, dict):
        raise PricingError("Bảng giá không hợp lệ.", "invalid_prices")
    clean: PriceTable = {}
    for plan in PAID_PLANS:
        row = table.get(plan)
        if not isinstance(row, dict):
            raise PricingError(f"Thiếu giá gói {plan}.", "invalid_prices")
        clean[plan] = {}
        for cycle in CYCLES:
            value = row.get(cycle)
            if not isinstance(value, int) or isinstance(value, bool):
                raise PricingError(f"Giá gói {plan} ({cycle}) phải là số nguyên.",
                                   "invalid_prices")
            if value < MIN_PRICE or value > MAX_PRICE:
                raise PricingError(
                    f"Giá gói {plan} phải từ {MIN_PRICE} đến {MAX_PRICE}.", "invalid_prices")
            clean[plan][cycle] = value
        if clean[plan]["annual"] > clean[plan]["monthly"]:
            raise PricingError(
                f"Giá trả theo năm của gói {plan} không được cao hơn giá theo tháng.",
                "invalid_prices")
        if clean[plan]["annual"] * 100 < clean[plan]["monthly"] * (100 - MAX_ANNUAL_DISCOUNT_PCT):
            raise PricingError(
                f"Giá trả theo năm của gói {plan} giảm quá {MAX_ANNUAL_DISCOUNT_PCT}% so với "
                "giá theo tháng; kiểm tra lại số 0.", "invalid_prices")
    return clean


def publish(db: Session, prices: Any, note: str, *, ip: str | None) -> dict[str, Any]:
    """Phát hành một phiên bản giá mới (không commit). Ghi nhật ký nền tảng."""
    clean = validate_table(prices)
    trimmed = note.strip()
    if len(trimmed) < 3:
        raise PricingError("Ghi lý do thay đổi giá (ít nhất 3 ký tự).", "note_required")
    versions = read_versions(db)
    new_version = {
        "version": int(versions[-1]["version"]) + 1,
        "prices": clean,
        "note": trimmed[:MAX_NOTE],
        "published_at": datetime.now(UTC).isoformat(),
    }
    kept = ([*versions, new_version])[-MAX_VERSIONS:]
    row = db.get(PlatformSetting, KEY)
    if row is None:
        row = PlatformSetting(key=KEY, value={"versions": kept})
        db.add(row)
    else:
        row.value = {"versions": kept}
    row.updated_at = datetime.now(UTC)
    record(db, "platform.pricing_published",
           details={"version": new_version["version"], "note": new_version["note"],
                    "prices": clean}, ip=ip)
    db.flush()
    return new_version
