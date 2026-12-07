"""Ánh xạ danh tính bên ngoài (GitHub, Google) sang tài khoản của hệ thống
(docs/design/auth-and-access.md mục 2.5).

- Đã liên kết: đăng nhập; có lời mời thì tham gia workspace đó (email đã xác minh phải trùng).
- Chưa liên kết, có lời mời: email đã xác minh phải trùng email lời mời; tạo tài khoản và
  thêm vào workspace.
- Chưa liên kết, không có lời mời: tạo tài khoản **chưa có workspace**; người dùng tự tạo
  workspace ở trang hoàn tất hồ sơ.
- Email trùng tài khoản đã có và **đã xác minh**: không tự liên kết (chống chiếm tài khoản);
  báo lỗi, người dùng đăng nhập tài khoản đó rồi liên kết.
- Email trùng tài khoản **chưa xác minh**: chủ thật của email (nhà cung cấp đã xác minh) nhận
  lại tài khoản; mật khẩu cũ bị xoá, mọi phiên bị thu hồi, MFA và mọi danh tính đã liên kết
  của người đăng ký trước bị gỡ (`_claim_unverified`).
- Email trùng tài khoản **do công ty cấp** (managed): luôn từ chối (`managed_no_link`). Tài
  khoản đó chưa xác minh email theo thiết kế nhưng chỉ đăng nhập bằng mật khẩu do công ty
  quản lý, không được gắn GitHub/Google cá nhân (auth/managed.py).
- Đăng nhập GitHub/Google thành công đánh dấu email của tài khoản là đã xác minh.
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

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..store.models import User, UserIdentity
from . import mfa
from .accounts import COMPANY_DOMAIN_MESSAGE, AccountError, create_account, find_user_by_email
from .audit import record
from .email_flow import mark_verified
from .invites import accept_invite, find_pending, join_invite
from .sessions import now, revoke_all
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
    # Có lời mời nhưng chưa nhận vì tài khoản bật MFA: nhận sau khi qua bước nhập mã, không
    # thêm thành viên workspace chỉ với yếu tố thứ nhất (GitHub/Google).
    invite_deferred: bool = False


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
    mark_verified(user)  # nhà cung cấp vừa xác nhận đúng email này
    if membership_of(db, inv.tenant_id, user.id) is None:
        join_invite(db, inv, user)
    return inv.tenant_id


def _claim_unverified(db: Session, user: User, provider: Provider,
                      ext: ExternalIdentity) -> None:
    """Chủ thật của email (nhà cung cấp đã xác minh) nhận lại tài khoản mật khẩu chưa xác minh
    mang email đó. Người đăng ký trước có thể là kẻ mạo danh, nên xoá mật khẩu của họ và thu
    hồi mọi phiên; chủ thật đặt mật khẩu mới qua "Quên mật khẩu" nếu muốn.

    Kẻ đăng ký trước còn có thể đã để lại chỗ bám khác, nên gỡ hết: MFA (nếu để lại, chủ thật bị
    khoá bởi mã TOTP của kẻ chiếm chỗ), mã khôi phục, bước chờ MFA đang mở, và mọi danh tính
    GitHub/Google đã liên kết (nếu để lại, kẻ đó vẫn đăng nhập được vào tài khoản)."""
    user.password_hash = None
    revoke_all(db, user.id)
    mfa.disable(db, user.id)
    db.execute(delete(UserIdentity).where(UserIdentity.user_id == user.id))
    mark_verified(user)
    _attach(db, user, provider, ext)
    record(db, "account.reclaimed", actor_id=user.id, target_id=user.id,
           details={"provider": provider})


def _existing_owner_account(db: Session, provider: Provider, ext: ExternalIdentity,
                            email: str) -> User | None:
    """Tài khoản sẵn có mang `email` (đã được nhà cung cấp xác minh). Chưa xác minh thì chủ
    thật nhận lại; đã xác minh thì không tự liên kết (đăng nhập tài khoản đó rồi liên kết)."""
    existing = find_user_by_email(db, email)
    if existing is None:
        return None
    if existing.account_kind == "managed":
        raise IdentityLoginError("managed_no_link")
    if existing.email_verified_at is not None or not existing.is_active:
        raise IdentityLoginError("email_exists")
    _claim_unverified(db, existing, provider, ext)
    return existing


def login_with_identity(db: Session, provider: Provider, ext: ExternalIdentity, *,
                        invite_token: str | None) -> IdentityLogin:
    linked = find_identity(db, provider, ext)
    if linked is not None:
        user = db.get(User, linked.user_id)
        if user is None or not user.is_active:
            raise IdentityLoginError("account_disabled")
        linked.login = ext.login[:100]
        linked.last_login_at = now()
        if user.email.lower() in ext.verified_emails:
            mark_verified(user)
        if invite_token:
            if mfa.is_enabled(db, user.id):
                return IdentityLogin(user, invite_deferred=True)
            return IdentityLogin(user, _join_with_invite(db, user, ext, invite_token))
        return IdentityLogin(user)

    if invite_token:
        found = find_pending(db, invite_token)
        if found is None:
            raise IdentityLoginError("invite_invalid")
        inv, _tenant = found
        if inv.email not in ext.verified_emails:
            raise IdentityLoginError("invite_email_mismatch")
        claimed = _existing_owner_account(db, provider, ext, inv.email)
        if claimed is not None:
            if membership_of(db, inv.tenant_id, claimed.id) is None:
                join_invite(db, inv, claimed)
            return IdentityLogin(claimed, inv.tenant_id)
        user = accept_invite(db, inv, name=ext.name or None, password=None)
        mark_verified(user)
        user.onboarding = "profile"  # xác nhận họ tên và đồng ý điều khoản (onboarding.py)
        _attach(db, user, provider, ext)
        return IdentityLogin(user, inv.tenant_id)

    if not ext.verified_emails:
        raise IdentityLoginError(f"{provider}_no_verified_email")
    for address in ext.verified_emails:
        claimed = _existing_owner_account(db, provider, ext, address)
        if claimed is not None:
            return IdentityLogin(claimed)
    email = ext.verified_emails[0]
    try:
        user = create_account(db, email=email, name=ext.name or email, password=None)
    except AccountError as exc:
        if str(exc) == COMPANY_DOMAIN_MESSAGE:
            raise IdentityLoginError("company_domain") from exc
        raise IdentityLoginError("email_exists") from exc
    mark_verified(user)
    # Chưa có workspace: trang hoàn tất hồ sơ hỏi tên workspace (onboarding.py).
    user.onboarding = "workspace"
    _attach(db, user, provider, ext)
    return IdentityLogin(user)


def link_identity(db: Session, user: User, provider: Provider, ext: ExternalIdentity) -> None:
    """Gắn danh tính GitHub/Google vào tài khoản đang đăng nhập. Mọi đường liên kết đi qua đây,
    nên quy tắc của tài khoản do công ty cấp nằm ở một chỗ: danh tính cá nhân nằm ngoài sự kiểm
    soát của công ty, không được gắn vào (cũng là đường đăng nhập thứ hai không qua chính sách
    MFA/mật khẩu của công ty)."""
    if user.account_kind == "managed":
        raise IdentityLoginError("managed_no_link")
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
