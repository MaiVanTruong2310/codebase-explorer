"""Ngữ cảnh tenant và người dùng của một request hoặc một lệnh CLI."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import User


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    # Mặc định quyền thấp nhất; ngữ cảnh từ phiên đăng nhập luôn đặt role thật của user.
    role: str = "developer"

    @classmethod
    def of(cls, user: User) -> TenantContext:
        return cls(user.tenant_id, user.id, user.role)


def dev_context(session: Session) -> TenantContext:
    """Ngữ cảnh của tài khoản test. Cần chạy `python -m explorer.cli seed`."""
    email = get_settings().dev_user_email.lower()
    user = session.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None:
        raise RuntimeError("Chưa có tài khoản test. Chạy `python -m explorer.cli seed` trước.")
    return TenantContext.of(user)
