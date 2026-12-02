"""Nhắc owner công ty Enterprise khi hợp đồng sắp hết hạn hoặc đã hết hạn.

Chạy định kỳ bằng lệnh `python -m explorer.cli contracts-sweep` (cron hoặc scheduler của nơi triển
khai; chưa có hàng đợi job). Mỗi mốc gửi đúng một lần cho mỗi kỳ hạn: 30 ngày, 7 ngày và khi đã
hết hạn. Gia hạn (đổi `ends_at`) thì xoá dấu đã gửi (api/routers/ops_companies.py) để kỳ hạn mới
được nhắc lại.

Khoá truy cập khi hết ân hạn không phụ thuộc lệnh này: nó được tính theo thời gian ở mỗi
request (auth/policy.py), nên không gửi được thư cũng không làm công ty được dùng quá hạn.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..mail import Mailer, templates
from ..store.models import Membership, Tenant, TenantContract, User
from .contracts import GRACE_DAYS

log = logging.getLogger(__name__)

_DATE = "%d/%m/%Y"


@dataclass(frozen=True, slots=True)
class SweepResult:
    sent: int
    companies: int
    skipped_no_owner: int


def _stage(contract: TenantContract, at: datetime) -> str | None:
    """Mốc cần nhắc bây giờ mà chưa gửi: "expired", "7", "30"; None nếu không có."""
    ends = contract.ends_at
    if ends is None:
        return None
    if at >= ends:
        return "expired" if contract.reminder_expired_at is None else None
    days = math.ceil((ends - at).total_seconds() / 86400)
    if days <= 7:
        return "7" if contract.reminder_7_at is None else None
    if days <= 30:
        return "30" if contract.reminder_30_at is None else None
    return None


def sweep(db: Session, mailer: Mailer, at: datetime) -> SweepResult:
    """Gửi thư nhắc tới owner các công ty tới mốc. Đánh dấu đã gửi khi có ít nhất một thư đi
    được; công ty không còn owner thì bỏ qua và thử lại lần chạy sau.

    Mỗi hợp đồng xử lý trong giao dịch riêng: khoá dòng (FOR UPDATE SKIP LOCKED) rồi kiểm lại
    mốc, gửi thư, đánh dấu và commit ngay. Hai lệnh sweep chạy chồng nhau không gửi trùng (lệnh
    sau bỏ qua dòng đang bị khoá), và lỗi giữa vòng lặp không làm các hợp đồng đã gửi bị gửi lại
    vì dấu đã được commit."""
    ids = list(db.scalars(select(TenantContract.tenant_id)
                          .join(Tenant, Tenant.id == TenantContract.tenant_id)
                          .where(Tenant.plan == "enterprise",
                                 TenantContract.ends_at.is_not(None))))
    db.rollback()  # kết thúc giao dịch đọc; từng hợp đồng bắt đầu giao dịch riêng
    sent = companies = no_owner = 0
    base = get_settings().app_base_url.rstrip("/")
    for tenant_id in ids:
        row = db.execute(select(TenantContract, Tenant)
                         .join(Tenant, Tenant.id == TenantContract.tenant_id)
                         .where(TenantContract.tenant_id == tenant_id)
                         .with_for_update(skip_locked=True, of=TenantContract)).first()
        if row is None:  # đang được lệnh sweep khác xử lý
            db.rollback()
            continue
        contract, tenant = row
        stage = _stage(contract, at)
        if stage is None or contract.ends_at is None:
            db.rollback()
            continue
        owners = list(db.scalars(
            select(User.email).join(Membership, Membership.user_id == User.id)
            .where(Membership.tenant_id == tenant.id, Membership.role == "owner",
                   Membership.is_active.is_(True), User.is_active.is_(True))))
        if not owners:
            no_owner += 1
            db.rollback()
            continue
        ends = contract.ends_at.strftime(_DATE)
        locks = (contract.ends_at + timedelta(days=GRACE_DAYS)).strftime(_DATE)
        delivered = 0
        for email in owners:
            message = templates.contract_expiring(email, tenant.name, stage, ends, locks,
                                                  f"{base}/console")
            if mailer.send(message):
                delivered += 1
        if delivered == 0:
            log.warning("không gửi được thư nhắc hợp đồng cho %s", tenant.slug)
            db.rollback()
            continue
        sent += delivered
        companies += 1
        if stage == "expired":
            contract.reminder_expired_at = at
        elif stage == "7":
            contract.reminder_7_at = at
            contract.reminder_30_at = contract.reminder_30_at or at
        else:
            contract.reminder_30_at = at
        db.commit()
    return SweepResult(sent=sent, companies=companies, skipped_no_owner=no_owner)
