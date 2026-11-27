"""Lời mời vào tenant do admin tạo. Admin tự gửi link; chưa có dịch vụ email.

Link chứa token gốc, chỉ trả về một lần lúc tạo; DB lưu SHA-256. Lời mời gắn với email: khi
chấp nhận bằng GitHub, email đã xác minh trên GitHub phải trùng email của lời mời.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import ROLES, Invite, Tenant, User
from .accounts import AccountError, find_user_by_email, normalize_email
from .passwords import hash_password
from .sessions import now
from .tokens import hash_token, new_token


def invite_status(inv: Invite) -> str:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.revoked_at is not None:
        return "revoked"
    if inv.expires_at <= now():
        return "expired"
    return "pending"


def invite_link(raw_token: str) -> str:
    return f"{get_settings().app_base_url.rstrip('/')}/invite/{raw_token}"


def create_invite(db: Session, admin: User, *, email: str, role: str, name: str = "",
                  job_title: str | None = None) -> tuple[str, Invite]:
    """Tạo lời mời mới; lời mời đang chờ cho cùng email bị thu hồi (link cũ hết hiệu lực)."""
    if role not in ROLES:
        raise AccountError("vai trò không hợp lệ")
    email = normalize_email(email)
    if find_user_by_email(db, email) is not None:
        raise AccountError("email đã có tài khoản")
    db.execute(update(Invite)
               .where(Invite.tenant_id == admin.tenant_id, Invite.email == email,
                      Invite.accepted_at.is_(None), Invite.revoked_at.is_(None))
               .values(revoked_at=now()))
    raw, digest = new_token()
    inv = Invite(tenant_id=admin.tenant_id, email=email, role=role, name=name.strip()[:200],
                 job_title=(job_title or "").strip()[:200] or None, token_hash=digest,
                 invited_by=admin.id,
                 expires_at=now() + timedelta(days=get_settings().invite_ttl_days))
    db.add(inv)
    db.flush()
    return raw, inv


def list_invites(db: Session, tenant_id: uuid.UUID) -> list[Invite]:
    return list(db.scalars(select(Invite).where(Invite.tenant_id == tenant_id)
                           .order_by(Invite.created_at.desc())))


def revoke_invite(db: Session, tenant_id: uuid.UUID, invite_id: uuid.UUID) -> bool:
    result = db.execute(update(Invite)
                        .where(Invite.tenant_id == tenant_id, Invite.id == invite_id,
                               Invite.accepted_at.is_(None), Invite.revoked_at.is_(None))
                        .values(revoked_at=now()))
    return bool(result.rowcount)  # type: ignore[attr-defined]


def find_pending(db: Session, raw_token: str) -> tuple[Invite, Tenant] | None:
    """Lời mời còn hiệu lực ứng với token; None nếu sai, hết hạn, đã dùng hoặc bị thu hồi."""
    row = db.execute(select(Invite, Tenant).join(Tenant, Tenant.id == Invite.tenant_id)
                     .where(Invite.token_hash == hash_token(raw_token))).first()
    if row is None or invite_status(row[0]) != "pending":
        return None
    return row[0], row[1]


def accept_invite(db: Session, inv: Invite, *, name: str | None,
                  password: str | None) -> User:
    """Tạo user trong tenant của lời mời. `password=None` khi chấp nhận qua GitHub."""
    if find_user_by_email(db, inv.email) is not None:
        raise AccountError("email đã có tài khoản")
    user = User(tenant_id=inv.tenant_id, email=inv.email, role=inv.role,
                name=(name or inv.name).strip()[:200], job_title=inv.job_title,
                password_hash=hash_password(password) if password is not None else None,
                is_active=True)
    db.add(user)
    inv.accepted_at = now()
    db.flush()
    return user
