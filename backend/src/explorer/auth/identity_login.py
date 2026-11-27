"""Ánh xạ danh tính bên ngoài (GitHub, Google) sang tài khoản của hệ thống
(docs/design/auth-and-access.md mục 2.5).

- Đã liên kết: đăng nhập; có lời mời thì tham gia workspace đó (email đã xác minh phải trùng).
- Chưa liên kết, có lời mời: email đã xác minh phải trùng email lời mời; tạo tài khoản và
  thêm vào workspace.
- Chưa liên kết, không có lời mời: tạo tài khoản **chưa có workspace**; người dùng tự tạo
  workspace ở trang hoàn tất hồ sơ.
- Email trùng tài khoản đã có: không tự liên kết (chống chiếm tài khoản); báo lỗi.
- `link` khi đã đăng nhập: gắn vào user hiện tại nếu danh tính chưa thuộc ai.

Không tự tạo workspace khi đăng nhập lần đầu (giống Supabase): người dùng chưa chắc muốn lập
công ty mới, có thể họ đang chờ được mời vào workspace có sẵn.

Mỗi user có tối đa một danh tính cho mỗi nhà cung cấp. Mã lỗi riêng của nhà cung cấp có dạng
`<provider>_...` (ví dụ `github_no_verified_email`) để giao diện hiện đúng thông điệp.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..store.models import User, UserIdentity
from .accounts import AccountError, create_account, find_user_by_email
from .invites import accept_invite, find_pending, join_invite
from .sessions import now
from .workspaces import membership_of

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


@dataclass(frozen=True, slots=True)
class IdentityLogin:
    user: User
    # Workspace mở sẵn sau khi đăng nhập (vừa tham gia qua lời mời); None: mặc định.
    tenant_id: uuid.UUID | None = None


def find_identity(db: Session, provider: Provider, ext: ExternalIdentity) -> UserIdentity | None:
    return db.get(UserIdentity, (provider, ext.id))


def identity_of(db: Session, user: User, provider: Provider) -> UserIdentity | None:
    return db.scalar(select(UserIdentity).where(UserIdentity.user_id == user.id,
                                                UserIdentity.provider == provider))


def _attach(db: Session, user: User, provider: Provider, ext: ExternalIdentity) -> None:
    db.add(UserIdentity(provider=provider, provider_user_id=ext.id, user_id=user.id,
                        login=ext.login[:100], last_login_at=now()))
    db.flush()


def _join_with_invite(db: Session, user: User, ext: ExternalIdentity,
                      invite_token: str) -> uuid.UUID:
    """Tài khoản đã có nhận lời mời khi đăng nhập qua link mời."""
    found = find_pending(db, invite_token)
    if found is None:
        raise IdentityLoginError("invite_invalid")
    inv, _tenant = found
    if inv.email not in ext.verified_emails or inv.email != user.email.lower():
        raise IdentityLoginError("invite_email_mismatch")
    if membership_of(db, inv.tenant_id, user.id) is None:
        join_invite(db, inv, user)
    return inv.tenant_id


def login_with_identity(db: Session, provider: Provider, ext: ExternalIdentity, *,
                        invite_token: str | None) -> IdentityLogin:
    linked = find_identity(db, provider, ext)
    if linked is not None:
        user = db.get(User, linked.user_id)
        if user is None or not user.is_active:
            raise IdentityLoginError("account_disabled")
        linked.login = ext.login[:100]
        linked.last_login_at = now()
        if invite_token:
            return IdentityLogin(user, _join_with_invite(db, user, ext, invite_token))
        return IdentityLogin(user)

    if invite_token:
        found = find_pending(db, invite_token)
        if found is None:
            raise IdentityLoginError("invite_invalid")
        inv, _tenant = found
        if inv.email not in ext.verified_emails:
            raise IdentityLoginError("invite_email_mismatch")
        if find_user_by_email(db, inv.email) is not None:
            # Email đã có tài khoản nhưng chưa liên kết nhà cung cấp này: đăng nhập tài khoản
            # đó trước rồi nhận lời mời, không tự liên kết.
            raise IdentityLoginError("email_exists")
        user = accept_invite(db, inv, name=ext.name or None, password=None)
        user.onboarding = "profile"  # xác nhận họ tên và đồng ý điều khoản (onboarding.py)
        _attach(db, user, provider, ext)
        return IdentityLogin(user, inv.tenant_id)

    if not ext.verified_emails:
        raise IdentityLoginError(f"{provider}_no_verified_email")
    if any(find_user_by_email(db, e) is not None for e in ext.verified_emails):
        raise IdentityLoginError("email_exists")
    email = ext.verified_emails[0]
    try:
        user = create_account(db, email=email, name=ext.name or email, password=None)
    except AccountError as exc:
        raise IdentityLoginError("email_exists") from exc
    # Chưa có workspace: trang hoàn tất hồ sơ hỏi tên workspace (onboarding.py).
    user.onboarding = "workspace"
    _attach(db, user, provider, ext)
    return IdentityLogin(user)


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
