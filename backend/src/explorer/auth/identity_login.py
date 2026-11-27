"""Ánh xạ danh tính bên ngoài (GitHub, Google) sang user của hệ thống
(docs/design/auth-and-access.md mục 2.5).

| Trường hợp | Xử lý |
|---|---|
| Đã liên kết | Đăng nhập |
| Chưa liên kết, có lời mời | Email đã xác minh phải trùng email lời mời; tạo user trong tenant |
| Chưa liên kết, không có lời mời | Đăng ký công ty mới, người này là admin |
| Email trùng tài khoản đã có | Không tự liên kết (chống chiếm tài khoản); báo lỗi |
| `link` khi đã đăng nhập | Gắn vào user hiện tại nếu danh tính chưa thuộc ai |

Mỗi user có tối đa một danh tính cho mỗi nhà cung cấp. Mã lỗi riêng của nhà cung cấp có dạng
`<provider>_...` (ví dụ `github_no_verified_email`) để giao diện hiện đúng thông điệp.
"""

from __future__ import annotations

from typing import Literal, Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..store.models import User, UserIdentity
from .accounts import create_tenant_with_admin, find_user_by_email
from .invites import accept_invite, find_pending
from .sessions import now

Provider = Literal["github", "google"]
PROVIDERS: tuple[Provider, ...] = ("github", "google")


class ExternalIdentity(Protocol):
    """Danh tính nhà cung cấp trả về sau khi người dùng đồng ý (xem github.py, google.py)."""

    @property
    def id(self) -> str: ...  # id cố định: id số của GitHub, `sub` của Google

    @property
    def login(self) -> str: ...  # hiển thị: username GitHub, email Google

    @property
    def name(self) -> str: ...

    @property
    def verified_emails(self) -> tuple[str, ...]: ...  # chữ thường, email chính đứng đầu


class IdentityLoginError(Exception):
    """`code` là mã lỗi ổn định để giao diện hiển thị thông điệp phù hợp."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def find_identity(db: Session, provider: Provider, ext: ExternalIdentity) -> UserIdentity | None:
    return db.get(UserIdentity, (provider, ext.id))


def identity_of(db: Session, user: User, provider: Provider) -> UserIdentity | None:
    return db.scalar(select(UserIdentity).where(UserIdentity.user_id == user.id,
                                                UserIdentity.provider == provider))


def _attach(db: Session, user: User, provider: Provider, ext: ExternalIdentity) -> None:
    db.add(UserIdentity(provider=provider, provider_user_id=ext.id, tenant_id=user.tenant_id,
                        user_id=user.id, login=ext.login[:100], last_login_at=now()))
    db.flush()


def login_with_identity(db: Session, provider: Provider, ext: ExternalIdentity, *,
                        invite_token: str | None) -> User:
    linked = find_identity(db, provider, ext)
    if linked is not None:
        user = db.get(User, linked.user_id)
        if user is None or not user.is_active:
            raise IdentityLoginError("account_disabled")
        linked.login = ext.login[:100]
        linked.last_login_at = now()
        return user

    if invite_token:
        found = find_pending(db, invite_token)
        if found is None:
            raise IdentityLoginError("invite_invalid")
        inv, _tenant = found
        if inv.email not in ext.verified_emails:
            raise IdentityLoginError("invite_email_mismatch")
        user = accept_invite(db, inv, name=ext.name or None, password=None)
        _attach(db, user, provider, ext)
        return user

    if not ext.verified_emails:
        raise IdentityLoginError(f"{provider}_no_verified_email")
    if any(find_user_by_email(db, e) is not None for e in ext.verified_emails):
        raise IdentityLoginError("email_exists")
    email = ext.verified_emails[0]
    company = ext.login if provider == "github" else (ext.name or email.split("@")[0])
    user = create_tenant_with_admin(db, company_name=company or email, email=email,
                                    name=ext.name or email, password=None)
    _attach(db, user, provider, ext)
    return user


def link_identity(db: Session, user: User, provider: Provider, ext: ExternalIdentity) -> None:
    linked = find_identity(db, provider, ext)
    if linked is not None:
        if linked.user_id != user.id:
            raise IdentityLoginError(f"{provider}_linked_elsewhere")
        return
    if identity_of(db, user, provider) is not None:
        raise IdentityLoginError("already_linked")
    _attach(db, user, provider, ext)


def unlink_identity(db: Session, user: User, provider: Provider) -> bool:
    """Chỉ gỡ khi user còn cách đăng nhập khác (mật khẩu hoặc danh tính khác)."""
    linked = identity_of(db, user, provider)
    if linked is None:
        return False
    others = db.scalar(select(func.count()).select_from(UserIdentity)
                       .where(UserIdentity.user_id == user.id,
                              UserIdentity.provider != provider)) or 0
    if not user.password_hash and others == 0:
        raise IdentityLoginError("last_login_method")
    db.delete(linked)
    db.flush()
    return True
