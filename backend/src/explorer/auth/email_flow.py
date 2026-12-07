"""Xác minh email, quên / đặt lại mật khẩu và gửi lời mời qua email.

Vì sao cần xác minh: lời mời gắn với email. Nếu không xác minh, ai cũng đăng ký được bằng
email của người khác rồi nhận lời mời gửi tới người đó (chiếm chỗ trong workspace của công ty).
Vì vậy:

- Nhận lời mời bằng tài khoản có sẵn (`join_invite`) chỉ được khi email đã xác minh.
- Email được coi là đã xác minh khi: bấm link xác minh; đặt lại mật khẩu qua link gửi tới
  email đó; hoặc đăng nhập GitHub/Google mà nhà cung cấp xác nhận đúng email đó.
- Nhận lời mời bằng link KHÔNG xác minh email: link có thể do admin tự chuyển tay, và người
  mời có thể là chính kẻ xấu (tự mời email của nạn nhân vào workspace của mình).
- Tài khoản mật khẩu chưa xác minh mà chủ thật của email đăng nhập GitHub/Google (đã xác
  minh) thì chủ thật nhận lại tài khoản: xoá mật khẩu cũ, thu hồi mọi phiên (identity_login).

Token: 256 bit ngẫu nhiên, DB lưu SHA-256, dùng một lần, có hạn, gắn với email lúc gửi. Phát
token mới thì token cũ cùng mục đích hết hiệu lực. Quên mật khẩu luôn trả cùng một kết quả
dù email có tài khoản hay không (không lộ ai đã đăng ký).
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..mail import Mailer, MailMessage, templates
from ..store.models import EmailToken, Invite, Tenant, User
from .accounts import AccountError, find_user_by_email, normalize_email
from .managed import clear_temp_password
from .passwords import hash_password
from .sessions import now, revoke_all
from .tokens import hash_token, new_token

VERIFY = "verify_email"
RESET = "reset_password"


def is_verified(user: User) -> bool:
    return user.email_verified_at is not None


def mark_verified(user: User) -> None:
    if user.email_verified_at is None:
        user.email_verified_at = now()


def _link(path: str, token: str) -> str:
    return f"{get_settings().app_base_url.rstrip('/')}{path}?token={token}"


def issue_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    """Token mới cho `user`; token cũ cùng mục đích chưa dùng thì hết hiệu lực."""
    invalidate_tokens(db, user.id, purpose)
    raw, digest = new_token()
    db.add(EmailToken(user_id=user.id, purpose=purpose, email=user.email.lower(),
                      token_hash=digest, expires_at=now() + ttl))
    db.flush()
    return raw


def invalidate_tokens(db: Session, user_id: uuid.UUID, purpose: str) -> None:
    """Huỷ mọi token chưa dùng của tài khoản cho một mục đích (không commit)."""
    db.execute(update(EmailToken)
               .where(EmailToken.user_id == user_id, EmailToken.purpose == purpose,
                      EmailToken.used_at.is_(None))
               .values(used_at=now()))


def consume_token(db: Session, raw: str, purpose: str) -> User | None:
    """User của token còn hiệu lực (đánh dấu đã dùng); None nếu sai, hết hạn, đã dùng, user bị
    khoá, hoặc email đã đổi từ lúc gửi."""
    row = db.execute(select(EmailToken, User).join(User, User.id == EmailToken.user_id)
                     .where(EmailToken.token_hash == hash_token(raw),
                            EmailToken.purpose == purpose)
                     .with_for_update(of=EmailToken)).first()
    if row is None:
        return None
    token, user = row
    if (token.used_at is not None or token.expires_at <= now() or not user.is_active
            or token.email != user.email.lower()):
        return None
    token.used_at = now()
    return user


def prepare_verification(db: Session, user: User) -> MailMessage | None:
    """Tạo token xác minh (chưa commit) và dựng thư; None khi email đã xác minh.

    Người gọi phải commit RỒI mới gửi thư: gửi trước khi commit thì lỡ commit hỏng, thư mang
    link không có token nào trong DB; và cuộc gọi mạng tới nhà cung cấp email không được chạy
    khi giao dịch DB còn mở."""
    if is_verified(user):
        return None
    hours = get_settings().email_verify_ttl_hours
    raw = issue_token(db, user, VERIFY, timedelta(hours=hours))
    return templates.verify_email(user.email, user.name, _link("/verify-email", raw), hours)


def send_verification(db: Session, mailer: Mailer, user: User) -> bool:
    """Gửi (lại) link xác minh ngay. Email đã xác minh thì không gửi, trả False. Chỉ dùng khi
    giao dịch đã commit hoặc không cần commit (xem `prepare_verification`)."""
    message = prepare_verification(db, user)
    return mailer.send(message) if message is not None else False


def verify_email(db: Session, raw: str) -> User | None:
    user = consume_token(db, raw, VERIFY)
    if user is not None:
        mark_verified(user)
    return user


def prepare_password_reset(db: Session, email: str) -> MailMessage | None:
    """Tạo token đặt lại mật khẩu (chưa commit) và dựng thư; None nếu email không có tài khoản
    đang hoạt động. Người gọi commit rồi gửi thư SAU khi đã trả lời, để thời gian phản hồi
    không khác nhau giữa email có và không có tài khoản (không lộ email nào đã đăng ký)."""
    try:
        address = normalize_email(email)
    except AccountError:
        return None
    user = find_user_by_email(db, address)
    if user is None or not user.is_active:
        return None
    if user.must_change_password:
        # Tài khoản đang ở mật khẩu tạm do công ty cấp (chưa kích hoạt, hoặc mật khẩu tạm đã
        # hết hạn): không tự kích hoạt qua "Quên mật khẩu", phải nhờ admin cấp lại mật khẩu tạm
        # (auth/managed.py). Vẫn trả None như email không có tài khoản, không lộ trạng thái.
        return None
    minutes = get_settings().password_reset_ttl_minutes
    raw = issue_token(db, user, RESET, timedelta(minutes=minutes))
    return templates.reset_password(user.email, user.name, _link("/reset-password", raw),
                                    minutes)


def request_password_reset(db: Session, mailer: Mailer, email: str) -> None:
    """Gửi ngay link đặt lại mật khẩu nếu email có tài khoản đang hoạt động; không báo kết
    quả cho người gọi. API dùng `prepare_password_reset` để gửi sau khi trả lời."""
    message = prepare_password_reset(db, email)
    if message is not None:
        mailer.send(message)


def reset_password(db: Session, raw: str, new_password: str) -> User | None:
    """Đặt mật khẩu mới bằng token; thu hồi mọi phiên cũ. Mở được link trong hộp thư tức là
    sở hữu email, nên đánh dấu email đã xác minh. `WeakPasswordError` khi mật khẩu yếu (token
    vẫn dùng lại được vì giao dịch bị huỷ)."""
    user = consume_token(db, raw, RESET)
    if user is None or user.must_change_password:
        # Tài khoản đang ở mật khẩu tạm do công ty cấp chỉ kích hoạt bằng mật khẩu tạm; link
        # phát trước khi admin cấp mật khẩu tạm không được dùng để vượt qua bước đó.
        return None
    user.password_hash = hash_password(new_password)
    clear_temp_password(user)
    mark_verified(user)
    revoke_all(db, user.id)
    db.flush()
    return user


def send_invite(db: Session, mailer: Mailer, inv: Invite, raw_token: str,
                inviter: User) -> bool:
    """Gửi link lời mời tới email được mời."""
    from .invites import invite_link  # tránh import vòng (invites dùng email_flow)

    tenant = db.get(Tenant, inv.tenant_id)
    days = get_settings().invite_ttl_days
    return mailer.send(templates.invite(inv.email, inviter.name or inviter.email,
                                        tenant.name if tenant else "", inv.role,
                                        invite_link(raw_token), days))
