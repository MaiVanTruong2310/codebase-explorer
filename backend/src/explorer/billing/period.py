"""Kỳ hạn gói trả phí: cấp kỳ khi Operator duyệt, gia hạn, và tự hạ gói khi quá hạn.

- Duyệt nâng gói (lên gói khác): kỳ mới bắt đầu ngay lúc duyệt, ngày đăng ký gói
  (`plan_started_at`) là lúc duyệt. Phần còn lại của kỳ gói cũ không được quy đổi.
- Duyệt gia hạn (cùng gói): nếu gói còn hạn hoặc đang trong thời gian ân hạn, kỳ mới nối tiếp
  ngày hết hạn cũ, nên trả sớm không mất ngày nào. Nếu gói đã về Starter hoặc chưa có kỳ hạn,
  kỳ mới bắt đầu lúc duyệt. Ngày đăng ký gói giữ nguyên khi gói vẫn còn.
- Teams: số seat của lần duyệt mới nhất (`plan_seats`) là hạn mức seat, có hiệu lực ngay. Vì
  vậy gia hạn với nhiều seat hơn khi gói còn hạn được tính như nâng gói (kỳ mới bắt đầu lúc
  duyệt), còn gia hạn với ít seat hơn khi kỳ đã trả chưa kết thúc bị chặn ngay lúc tạo yêu
  cầu (billing/plan_requests.py::create), để không mất seat đã trả của kỳ đang chạy. Thêm seat
  bằng chu kỳ ngắn hơn phần còn lại của kỳ cũng bị chặn (`shortens_paid_period`), vì kỳ mới
  sẽ kết thúc trước ngày hết hạn đã trả.
- Một kỳ dài 1 hoặc 12 tháng theo lịch (`add_months`): 31/01 + 1 tháng = 28 hoặc 29/02.
- Quá `plan_expires_at` + `GRACE_DAYS` ngày mà chưa gia hạn thì workspace về Starter
  (`expire_if_due`). Repo và thành viên giữ nguyên, như khi tự hạ gói.

Khi nào việc hạ gói xảy ra: không có tiến trình nền (worker/main.py còn trống), nên
`expire_if_due` chạy ở request kế tiếp của workspace (api/deps.py::get_principal), và lệnh
`python -m explorer.cli expire-plans` quét mọi workspace quá hạn (chạy định kỳ bằng cron).
Workspace không có request nào và chưa chạy lệnh quét thì vẫn giữ gói trong DB, nhưng không ai
dùng được gói đó mà không đi qua `get_principal`.

Giới hạn: chưa gửi email nhắc gia hạn; nâng gói giữa kỳ không trừ tiền phần còn lại.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..auth.audit import record
from ..core.plans import DEFAULT_PLAN, MONTHS, BillingCycle
from ..store.models import PlanRequest, Tenant

GRACE_DAYS = 3
GRACE = timedelta(days=GRACE_DAYS)


def add_months(start: datetime, months: int) -> datetime:
    """Cộng tháng theo lịch, ngày vượt cuối tháng thì lấy ngày cuối tháng."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


def renew_by(expires_at: datetime | None) -> datetime | None:
    """Hạn chót gia hạn: sau mốc này workspace về Starter."""
    return expires_at + GRACE if expires_at is not None else None


def effective_plan(tenant: Tenant, now: datetime | None = None) -> str:
    """Gói đang có hiệu lực, cho các chỗ chỉ đọc (/me, danh sách workspace, trang Operator):
    quá hạn chót gia hạn thì là Starter dù `expire_if_due` chưa chạy. Không ghi DB, nên dùng
    được trong request GET mà không đổi gói ngầm; việc hạ gói thật vẫn ở `expire_if_due`."""
    expires = tenant.plan_expires_at
    if expires is not None and (now or datetime.now(UTC)) >= expires + GRACE:
        return DEFAULT_PLAN
    return tenant.plan


def still_valid(tenant: Tenant, now: datetime) -> bool:
    """Gói trả phí còn hạn hoặc đang trong thời gian ân hạn."""
    expires = tenant.plan_expires_at
    return expires is not None and now < expires + GRACE


def in_paid_period(tenant: Tenant, now: datetime) -> bool:
    """Đang trong kỳ đã trả tiền, không tính thời gian ân hạn (kỳ đã kết thúc nhưng chưa hạ
    gói)."""
    expires = tenant.plan_expires_at
    return expires is not None and now < expires


def adds_seats(tenant: Tenant, to_plan: str, seats: int) -> bool:
    """Yêu cầu Teams thêm seat so với số seat đã trả: số seat mới có hiệu lực ngay."""
    return (to_plan == "teams" and tenant.plan == "teams" and tenant.plan_seats is not None
            and seats > tenant.plan_seats)


def shortens_paid_period(tenant: Tenant, to_plan: str, cycle: str, seats: int,
                         now: datetime) -> bool:
    """Thêm seat giữa kỳ bằng chu kỳ ngắn hơn phần còn lại của kỳ đã trả (đang gói năm còn
    11 tháng mà mua thêm seat theo tháng): kỳ mới bắt đầu lúc duyệt (`apply_approved`) nên
    ngày hết hạn bị kéo lùi và mất phần đã trả. Người tạo yêu cầu phải chọn chu kỳ đủ dài."""
    expires = tenant.plan_expires_at
    if expires is None or not in_paid_period(tenant, now) or not adds_seats(tenant, to_plan,
                                                                              seats):
        return False
    months = MONTHS["annual" if cycle == "annual" else "monthly"]
    return add_months(now, months) < expires


def apply_approved(tenant: Tenant, req: PlanRequest, now: datetime) -> None:
    """Cấp kỳ cho yêu cầu vừa duyệt và cập nhật gói của workspace (người gọi đã khoá dòng
    tenant và đã kiểm tra yêu cầu đang chờ)."""
    expires = tenant.plan_expires_at
    same_plan = tenant.plan == req.to_plan
    valid = still_valid(tenant, now)
    # Teams thêm seat giữa kỳ: số seat mới có hiệu lực ngay nên kỳ mới cũng bắt đầu ngay, như
    # nâng gói. Nếu nối tiếp kỳ cũ thì phần còn lại của kỳ cũ được dùng thêm seat miễn phí.
    # Chu kỳ ngắn hơn phần còn lại của kỳ cũ bị chặn từ lúc tạo yêu cầu (`shortens_paid_period`).
    more_seats = adds_seats(tenant, req.to_plan, req.seats)
    continues = same_plan and valid and not more_seats
    start = expires if continues and expires is not None else now
    if not (same_plan and tenant.plan_started_at is not None):
        tenant.plan_started_at = now
    cycle: BillingCycle = "annual" if req.cycle == "annual" else "monthly"
    end = add_months(start, MONTHS[cycle])
    tenant.plan = req.to_plan
    tenant.plan_expires_at = end
    tenant.plan_cycle = cycle
    tenant.plan_seats = req.seats
    req.period_start, req.period_end = start, end


def clear(tenant: Tenant) -> None:
    """Bỏ kỳ hạn khi về Starter (tự hạ gói hoặc quá hạn)."""
    tenant.plan_started_at = None
    tenant.plan_expires_at = None
    tenant.plan_cycle = None
    tenant.plan_seats = None


def expire_if_due(db: Session, tenant: Tenant, now: datetime | None = None) -> bool:
    """Quá hạn chót gia hạn thì đưa workspace về Starter (không commit). Trả True nếu vừa
    hạ gói.

    Dùng UPDATE có điều kiện thay cho đọc rồi ghi: nếu Operator vừa duyệt gia hạn (đã đổi
    `plan_expires_at`) thì điều kiện không còn đúng và không hạ gói nhầm."""
    now = now or datetime.now(UTC)
    expires = tenant.plan_expires_at
    if expires is None or now < expires + GRACE or tenant.plan == DEFAULT_PLAN:
        return False
    old = tenant.plan
    result = db.execute(
        update(Tenant)
        .where(Tenant.id == tenant.id, Tenant.plan_expires_at == expires,
               Tenant.plan != DEFAULT_PLAN)
        .values(plan=DEFAULT_PLAN, plan_started_at=None, plan_expires_at=None,
                plan_cycle=None, plan_seats=None)
        .execution_options(synchronize_session=False))
    db.refresh(tenant)
    if getattr(result, "rowcount", 0) != 1:
        return False
    record(db, "workspace.plan_expired", tenant_id=tenant.id,
           details={"from": old, "to": DEFAULT_PLAN, "expired_at": expires.isoformat()})
    return True


def expire_all(db: Session, now: datetime | None = None) -> list[uuid.UUID]:
    """Hạ gói mọi workspace đã quá hạn chót gia hạn (không commit). Trả danh sách id."""
    now = now or datetime.now(UTC)
    due = db.scalars(select(Tenant).where(Tenant.plan_expires_at.is_not(None),
                                          Tenant.plan_expires_at < now - GRACE))
    return [t.id for t in list(due) if expire_if_due(db, t, now)]
