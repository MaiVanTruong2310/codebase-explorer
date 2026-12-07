"""Hạn mức của workspace có tính số seat đã trả (Teams) và hợp đồng Enterprise.

`core.plans.limits_of(plan)` trả hạn mức mặc định của gói. Teams lấy số seat từ
`tenants.plan_seats` (`teams_seat_limit`). Công ty Enterprise có thể có hợp
đồng (`tenant_contracts`) ghi đè số seat, số repo và số file mỗi repo; cột để trống là dùng mặc
định của gói. Gói khác Enterprise bỏ qua hợp đồng. `ends_at` chưa tự hạ gói (giai đoạn E4), nên
hợp đồng hết hạn vẫn áp hạn mức của nó (chặt hơn, không rộng hơn).

Trang Bảng giá ghi "Tùy chỉnh" cho Enterprise; mọi số ghi đè đều không vượt giới hạn kỹ thuật
`TECH_MAX_FILES`.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from ..core.plans import (
    TEAMS_MAX_SEATS,
    TEAMS_MIN_SEATS,
    TECH_MAX_FILES,
    PlanLimits,
    limits_of,
)
from ..store.models import Tenant, TenantContract

# Sau khi hợp đồng hết hạn, công ty còn dùng bình thường thêm chừng này ngày (kèm cảnh báo) rồi
# mới bị khoá chờ gia hạn. Khoá chỉ chặn truy cập, không xoá dữ liệu; Operator gia hạn là mở
# lại ngay.
GRACE_DAYS = 14
EXPIRING_DAYS = 30

ContractState = Literal["active", "expiring", "grace", "expired"]


@dataclass(frozen=True, slots=True)
class ContractStatus:
    state: ContractState
    ends_at: datetime | None
    # Số ngày còn lại tới `ends_at` (làm tròn lên); None khi không có hạn hoặc đã qua hạn.
    days_left: int | None
    # Khi nào bị khoá chờ (hết ân hạn); None khi không có hạn.
    locks_at: datetime | None


def contract_status(contract: TenantContract | None, at: datetime) -> ContractStatus:
    """Trạng thái hợp đồng: active (còn hạn hoặc không có hạn), expiring (còn dưới
    `EXPIRING_DAYS` ngày), grace (đã hết hạn, còn ân hạn), expired (hết ân hạn, bị khoá chờ)."""
    ends = contract.ends_at if contract else None
    if ends is None:
        return ContractStatus("active", None, None, None)
    locks = ends + timedelta(days=GRACE_DAYS)
    if at < ends:
        days = math.ceil((ends - at).total_seconds() / 86400)
        return ContractStatus("expiring" if days <= EXPIRING_DAYS else "active", ends, days,
                              locks)
    return ContractStatus("grace" if at < locks else "expired", ends, None, locks)


def tenant_contract_status(db: Session, tenant: Tenant, at: datetime) -> ContractStatus | None:
    """Trạng thái hợp đồng của workspace Enterprise; None với gói khác (không có hợp đồng)."""
    if tenant.plan != "enterprise":
        return None
    return contract_status(db.get(TenantContract, tenant.id), at)


def teams_seat_limit(plan_seats: int | None) -> int:
    """Số seat của workspace Teams: số seat đã trả ở lần duyệt gần nhất (`tenants.plan_seats`,
    billing/period.py), kẹp trong [`TEAMS_MIN_SEATS`, `TEAMS_MAX_SEATS`].

    `plan_seats` trống chỉ còn ở workspace Teams cũ, lên gói trước khi có thanh toán theo seat:
    giữ mức trần như trước để không chặn họ; lần gia hạn đầu tiên sẽ ghi số seat thật."""
    if plan_seats is None:
        return TEAMS_MAX_SEATS
    return max(TEAMS_MIN_SEATS, min(plan_seats, TEAMS_MAX_SEATS))


def limits_for(db: Session, tenant: Tenant) -> PlanLimits:
    """Hạn mức đang áp dụng cho workspace."""
    base = limits_of(tenant.plan)
    if base.plan == "teams":
        return dataclasses.replace(base, max_members=teams_seat_limit(tenant.plan_seats))
    if base.plan != "enterprise":
        return base
    contract = db.get(TenantContract, tenant.id)
    if contract is None:
        return base
    return dataclasses.replace(
        base,
        max_members=contract.seat_limit if contract.seat_limit is not None else base.max_members,
        max_repos=contract.repo_limit if contract.repo_limit is not None else base.max_repos,
        max_files=(min(contract.max_files, TECH_MAX_FILES)
                   if contract.max_files is not None else base.max_files))
