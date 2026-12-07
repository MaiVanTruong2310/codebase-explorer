"""Đếm và giữ chỗ (seat) của workspace theo gói (core/plans.py).

Một seat là một thành viên (kể cả đang bị khoá) hoặc một lời mời đang chờ chưa hết hạn.
Lời mời tính vào seat ngay lúc tạo, để không mời vượt hạn mức rồi người nhận mới bị chặn.

Kiểm tra hai lần:

- Lúc tạo lời mời: số seat đang dùng phải còn dưới hạn mức.
- Lúc nhận lời mời: lời mời đã được tính từ trước nên không tính lại; nếu workspace đã hạ
  gói sau khi mời, việc nhận bị chặn.

Hai yêu cầu cùng lúc (hai người nhận lời mời, hoặc hai admin mời) phải xếp hàng: khoá dòng
`tenants` (FOR UPDATE) trước khi đếm, khoá giữ tới khi commit. Nếu chỉ đếm không khoá, cả hai
cùng thấy "còn 1 chỗ" và workspace vượt hạn mức.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..billing.contracts import limits_for
from ..billing.period import expire_if_due
from ..core.plans import check_new_member
from ..store.models import Invite, Membership, Tenant
from .sessions import now


def lock_tenant(db: Session, tenant_id: uuid.UUID) -> Tenant | None:
    """Khoá dòng `tenants` (FOR UPDATE) và NẠP LẠI đối tượng từ DB. Bắt buộc đọc kết quả bằng
    `scalar`: `populate_existing` chỉ nạp lại khi hàng được fetch, còn `execute` mà bỏ kết quả
    thì chỉ lấy khoá và đối tượng đang ở identity map vẫn mang giá trị cũ (gói đã bị Operator
    đổi trong lúc chờ khoá). Thứ tự khoá chung của hệ thống: tenant, rồi invite / plan_request."""
    return db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update()
                     .execution_options(populate_existing=True))


def seats_used(db: Session, tenant_id: uuid.UUID,
               exclude_invite: uuid.UUID | None = None) -> int:
    members = db.scalar(select(func.count()).select_from(Membership)
                        .where(Membership.tenant_id == tenant_id)) or 0
    pending = (select(func.count()).select_from(Invite)
               .where(Invite.tenant_id == tenant_id, Invite.accepted_at.is_(None),
                      Invite.revoked_at.is_(None), Invite.expires_at > now()))
    if exclude_invite is not None:
        pending = pending.where(Invite.id != exclude_invite)
    return members + (db.scalar(pending) or 0)


def ensure_seat_available(db: Session, tenant_id: uuid.UUID, *,
                          accepting: uuid.UUID | None = None) -> None:
    """Ném `PlanLimitError` khi workspace hết seat. `accepting`: id lời mời đang được nhận
    (không tính chính nó). Phải gọi trong cùng giao dịch với việc tạo lời mời hay thêm thành
    viên."""
    tenant = lock_tenant(db, tenant_id)
    if tenant is None:
        return  # workspace không còn: thao tác chính sẽ tự báo lỗi
    # Nhận lời mời không đi qua `get_principal` (nơi thường hạ gói quá hạn), nên hạ ở đây:
    # workspace Teams đã quá hạn không được nhận thêm người theo hạn mức Teams.
    expire_if_due(db, tenant, now())
    check_new_member(limits_for(db, tenant),
                     seats_used(db, tenant_id, exclude_invite=accepting))
