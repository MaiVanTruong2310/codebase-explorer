"""Tạo tenant và tài khoản test dùng khi chưa có auth. Chạy nhiều lần không tạo trùng."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from .models import Membership, Tenant, User


def ensure_dev_account(session: Session) -> User:
    settings = get_settings()
    tenant = session.scalar(select(Tenant).where(Tenant.slug == settings.dev_tenant_slug))
    if tenant is None:
        # Workspace phát triển dùng gói Pro để mọi tính năng phân tích chạy được; đổi gói qua
        # PUT /api/tenant/plan. Workspace khách tạo mới mặc định Starter (xem core.plans).
        tenant = Tenant(slug=settings.dev_tenant_slug, name="Tenant test (chưa có auth)",
                        plan="pro")
        session.add(tenant)
        session.flush()
    user = session.scalar(select(User).where(User.email == settings.dev_user_email))
    if user is None:
        # Không có mật khẩu: tài khoản chỉ dùng làm ngữ cảnh tenant cho tới khi làm auth.
        user = User(email=settings.dev_user_email, password_hash=None,
                    email_verified_at=func.now())
        session.add(user)
        session.flush()
    if session.get(Membership, (tenant.id, user.id)) is None:
        session.add(Membership(tenant_id=tenant.id, user_id=user.id, role="owner",
                               is_active=True))
        session.flush()
    return user
