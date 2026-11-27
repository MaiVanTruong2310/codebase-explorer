"""Tài khoản: chuẩn hoá email, đăng ký công ty mới, đăng nhập bằng mật khẩu."""

from __future__ import annotations

import re
import secrets
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..store.models import Tenant, User
from .passwords import hash_password, needs_rehash, verify_password

# Đủ để chặn chuỗi rõ ràng không phải email; không thay được việc xác minh email.
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_SLUG_MAX = 48


class AccountError(ValueError):
    """Lỗi người dùng sửa được (email sai định dạng, email đã có tài khoản...)."""


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    if len(value) > 320 or not _EMAIL_RE.match(value):
        raise AccountError("email không hợp lệ")
    return value


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


def slugify(name: str) -> str:
    """`Công ty Ánh Dương` -> `cong-ty-anh-duong`."""
    text = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return slug[:_SLUG_MAX].strip("-") or "workspace"


def unique_slug(db: Session, name: str) -> str:
    base = slugify(name)
    slug = base
    while db.scalar(select(Tenant.id).where(Tenant.slug == slug)) is not None:
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


def create_account(db: Session, *, email: str, name: str, password: str | None) -> User:
    """Tạo tài khoản chưa thuộc workspace nào. `password=None` khi đăng ký qua GitHub/Google."""
    email = normalize_email(email)
    if find_user_by_email(db, email) is not None:
        raise AccountError("email đã có tài khoản")
    password_hash = hash_password(password) if password is not None else None
    user = User(email=email, name=name.strip()[:200], password_hash=password_hash,
                is_active=True)
    db.add(user)
    db.flush()
    return user


def create_tenant_with_admin(db: Session, *, company_name: str, email: str, name: str,
                             password: str | None) -> tuple[User, Tenant]:
    """Đăng ký bằng form: tạo tài khoản và workspace đầu tiên, người đăng ký là owner."""
    from .workspaces import create_workspace  # tránh import vòng: workspaces dùng module này

    if not company_name.strip():
        raise AccountError("thiếu tên công ty")
    user = create_account(db, email=email, name=name, password=password)
    return user, create_workspace(db, user, company_name).tenant


def authenticate(db: Session, email: str, password: str) -> User | None:
    """User đang hoạt động có mật khẩu khớp; None trong mọi trường hợp khác.

    Không phân biệt "không có email" với "sai mật khẩu", và luôn chạy argon2 một lần.
    """
    try:
        email = normalize_email(email)
    except AccountError:
        verify_password(None, password)
        return None
    user = find_user_by_email(db, email)
    if not verify_password(user.password_hash if user else None, password):
        return None
    assert user is not None
    if not user.is_active:
        return None
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user
