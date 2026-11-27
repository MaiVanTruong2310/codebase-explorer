"""Ngữ cảnh workspace (tenant) và người dùng của một request hoặc một lệnh CLI."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import Membership, User


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    # Vai trò trong workspace này (memberships.role). Mặc định quyền thấp nhất.
    role: str = "read_only"

    @classmethod
    def of(cls, membership: Membership) -> TenantContext:
        return cls(membership.tenant_id, membership.user_id, membership.role)


def dev_context(session: Session) -> TenantContext:
    """Ngữ cảnh của tài khoản test ở workspace test. Cần chạy `python -m explorer.cli seed`."""
    email = get_settings().dev_user_email.lower()
    row = session.scalar(
        select(Membership).join(User, User.id == Membership.user_id)
        .where(User.email == email, User.is_active.is_(True), Membership.is_active.is_(True))
        .order_by(Membership.created_at))
    if row is None:
        raise RuntimeError("Chưa có tài khoản test. Chạy `python -m explorer.cli seed` trước.")
    return TenantContext.of(row)
