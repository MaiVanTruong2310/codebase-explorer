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


def dev_context(session: Session) -> TenantContext:
    """Ngữ cảnh của tài khoản test (khi chưa có auth). Cần chạy `python -m explorer.cli seed`."""
    email = get_settings().dev_user_email
    user = session.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None:
        raise RuntimeError("Chưa có tài khoản test. Chạy `python -m explorer.cli seed` trước.")
    return TenantContext(user.tenant_id, user.id)
