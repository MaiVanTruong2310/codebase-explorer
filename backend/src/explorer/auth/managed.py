"""Tài khoản managed: tài khoản do công ty Enterprise cấp, bị khoá vào đúng một công ty.

Thiết kế: docs/design/enterprise-plan.md. Khác tài khoản `personal` (tự đăng ký, nhiều
workspace), tài khoản managed:

- Chỉ tạo bởi Operator (chủ công ty đầu tiên) hoặc admin công ty; không tự đăng ký, không nhận
  lời mời của workspace khác, không tạo workspace, không rời công ty (`ensure_can_join`,
  `auth/workspaces.py::create_workspace`, `POST /workspace/leave`).
- Email phải thuộc domain đã xác minh của công ty (`tenant_domains`) và không là domain email
  miễn phí.
- Được cấp bằng **mật khẩu tạm**: sinh ngẫu nhiên, trả cho người cấp đúng một lần, DB chỉ lưu
  hash. Người dùng phải đổi ở lần đăng nhập đầu; quá hạn thì không đăng nhập được cho tới khi
  được cấp lại. Mật khẩu tạm không bao giờ vào log, nhật ký hay kết quả API về sau.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..store.models import Membership, Tenant, TenantContract, TenantDomain, User
from .accounts import AccountError, create_account, find_user_by_email, normalize_email
from .passwords import hash_password

TTL_MIN_HOURS = 1
TTL_MAX_HOURS = 168  # 7 ngày; giới hạn cứng ở backend, công ty không đặt vô hạn được
TTL_DEFAULT_HOURS = 72

# Domain email miễn phí / cá nhân: không công ty nào "sở hữu" được. Danh sách không đầy đủ, chỉ
# chặn các nhà cung cấp phổ biến; việc xác minh domain mới là hàng rào thật.
FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.com.vn", "outlook.com", "hotmail.com",
    "live.com", "msn.com", "icloud.com", "me.com", "proton.me", "protonmail.com", "aol.com",
    "zoho.com", "gmx.com", "mail.com", "yandex.com", "qq.com", "163.com", "naver.com",
})

_DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
# Bỏ ký tự dễ nhầm (0/O, 1/l/I) để người nhận gõ lại được mật khẩu đọc qua điện thoại.
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class ManagedAccountError(AccountError):
    """Lỗi người cấp tài khoản sửa được; thông điệp hiển thị thẳng."""


def normalize_domain(raw: str) -> str:
    """Domain chuẩn (chữ thường, không `@`); lỗi nếu sai định dạng hoặc là domain miễn phí."""
    domain = raw.strip().lower().lstrip("@").rstrip(".")
    if not _DOMAIN_RE.match(domain):
        raise ManagedAccountError("domain không hợp lệ")
    if domain in FREE_MAIL_DOMAINS:
        raise ManagedAccountError("domain email miễn phí không dùng làm domain công ty được")
    return domain


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[1].lower()


def clamp_ttl(hours: int | None) -> int:
    if hours is None:
        return TTL_DEFAULT_HOURS
    return max(TTL_MIN_HOURS, min(TTL_MAX_HOURS, hours))


def generate_temp_password() -> str:
    """12 ký tự ngẫu nhiên (CSPRNG) chia 3 nhóm bằng dấu gạch: `abcd-EFGH-2345`."""
    groups = ("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))
    return "-".join(groups)


def verified_domains(db: Session, tenant_id: uuid.UUID) -> set[str]:
    rows = db.scalars(select(TenantDomain.domain)
                      .where(TenantDomain.tenant_id == tenant_id,
                             TenantDomain.verified_at.is_not(None)))
    return set(rows)


def ensure_email_in_company_domain(db: Session, tenant_id: uuid.UUID, email: str) -> None:
    if email_domain(email) not in verified_domains(db, tenant_id):
        raise ManagedAccountError("email phải thuộc domain đã xác minh của công ty")


def ttl_hours_of(db: Session, tenant_id: uuid.UUID) -> int:
    contract = db.get(TenantContract, tenant_id)
    return clamp_ttl(contract.temp_password_ttl_hours if contract else None)


def issue_temp_password(user: User, *, ttl_hours: int, at: datetime) -> tuple[str, datetime]:
    """Đặt mật khẩu tạm mới cho tài khoản (mật khẩu cũ mất hiệu lực ngay). Trả (mật khẩu, hạn).
    Người gọi tự thu hồi phiên cũ nếu cần và commit."""
    password = generate_temp_password()
    expires = at + timedelta(hours=clamp_ttl(ttl_hours))
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.temp_password_expires_at = expires
    return password, expires


def clear_temp_password(user: User) -> None:
    """Gọi khi người dùng tự đặt mật khẩu mới (đổi mật khẩu hoặc đặt lại qua email)."""
    user.must_change_password = False
    user.temp_password_expires_at = None


def temp_password_expired(user: User, at: datetime) -> bool:
    return (user.must_change_password and user.temp_password_expires_at is not None
            and user.temp_password_expires_at <= at)


def reclaim_unverified(db: Session, tenant_id: uuid.UUID, email: str) -> bool:
    """Gỡ tài khoản cá nhân chiếm chỗ email công ty, nếu chưa từng xác minh email.

    Người ngoài có thể đăng ký `ceo@acme.com` trước khi công ty xác minh domain (sau đó thì
    `accounts.create_account` đã chặn). Tài khoản chưa xác minh email chưa chứng minh được là
    chủ hộp thư, nên công ty sở hữu domain được lấy lại email đó. Chỉ gỡ khi tài khoản không là
    thành viên của workspace nào có người khác: workspace chỉ có mình người đó bị xoá theo (đó
    là dữ liệu của kẻ chiếm chỗ). Tài khoản đã xác minh email, hoặc đang ở workspace chung với
    người khác, thì giữ nguyên và việc cấp tài khoản báo "email đã có tài khoản".

    Trả True nếu đã gỡ, và ghi sự kiện `domain.account_reclaimed` vào nhật ký của công ty
    `tenant_id`. Người gọi đã kiểm tra email thuộc domain đã xác minh của công ty."""
    from .audit import record  # tránh import vòng

    user = find_user_by_email(db, email)
    if user is None or user.account_kind != "personal" or user.email_verified_at is not None:
        return False
    solo_ids = list(db.scalars(select(Membership.tenant_id)
                               .where(Membership.user_id == user.id)))
    for solo_id in solo_ids:
        others = db.scalar(select(func.count()).select_from(Membership)
                           .where(Membership.tenant_id == solo_id,
                                  Membership.user_id != user.id))
        if others:
            return False
    for solo_id in solo_ids:
        owned = db.get(Tenant, solo_id)
        if owned is not None:
            db.delete(owned)
    db.delete(user)
    db.flush()
    record(db, "domain.account_reclaimed", tenant_id=tenant_id,
           details={"email": email, "workspaces_removed": len(solo_ids)})
    return True


def create_managed_account(db: Session, tenant: Tenant, *, email: str, name: str,
                           ttl_hours: int, at: datetime) -> tuple[User, str, datetime]:
    """Tạo tài khoản managed của `tenant` kèm mật khẩu tạm; chưa thêm vào workspace (người gọi
    gọi `workspaces.add_member`). Trả (tài khoản, mật khẩu tạm, hạn). `AccountError` khi email
    sai domain công ty hoặc đã có tài khoản (kể cả tài khoản cá nhân: không chuyển đổi)."""
    email = normalize_email(email)
    ensure_email_in_company_domain(db, tenant.id, email)
    reclaim_unverified(db, tenant.id, email)
    password = generate_temp_password()
    user = create_account(db, email=email, name=name or email.split("@", 1)[0],
                          password=password, managed=True)
    user.account_kind = "managed"
    user.managed_tenant_id = tenant.id
    user.must_change_password = True
    user.temp_password_expires_at = at + timedelta(hours=clamp_ttl(ttl_hours))
    db.flush()
    return user, password, user.temp_password_expires_at
