"""Đăng nhập khu Operator trên web: tên đăng nhập + mật khẩu + mã TOTP, kiểm tra ở backend.

Trước đây trang /ops/login so mật khẩu với bản băm nằm trong bundle JS (VITE_OPS_*), nên
không gắn được xác thực 2 lớp thật: secret TOTP đặt ở trình duyệt thì ai cũng sinh được mã.
Nay mọi bước kiểm tra nằm ở đây:

- Một tài khoản Operator, cấu hình bằng biến môi trường bí mật `OPS_LOGIN`,
  `OPS_PASSWORD_HASH` (argon2id) và `OPS_TOTP_SECRET` (Base32), tạo bằng
  `python -m explorer.cli ops-account <tên>`. Thiếu một trong ba thì không đăng nhập được:
  MFA là bắt buộc với Operator.
- Mã TOTP dùng lõi của auth/mfa.py (SHA-1, 6 số, 30 giây, lệch ±1 bước). Bước của mã hợp lệ
  gần nhất lưu ở `platform_settings` (key `ops_totp`), khoá dòng khi kiểm tra, nên mỗi mã chỉ
  dùng được một lần.
- Luôn kiểm cả mật khẩu và mã, kể cả khi tên đăng nhập sai, và chỉ trả một thông báo lỗi
  chung: người dò không biết bước nào sai.
- Phiên ở bảng `ops_sessions`, cookie `cbx_ops` (HttpOnly, SameSite=Strict, chỉ gửi tới
  `/api/ops`). Hết hạn sau SESSION_MAX hoặc khi không thao tác quá SESSION_IDLE.

Khoá `X-Ops-Key` (ops/keys.py) vẫn dùng được cho script gọi API trực tiếp; trên web không
cần nhập khoá nữa.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..auth import mfa
from ..auth.passwords import hash_password, verify_password
from ..auth.tokens import hash_token, new_token
from ..core.config import get_settings
from ..store.models import OpsSession, PlatformSetting

COOKIE_NAME = "cbx_ops"
COOKIE_PATH = "/api/ops"
SESSION_MAX = timedelta(hours=8)
SESSION_IDLE = timedelta(minutes=15)
# Ghi `last_seen_at` tối đa một lần mỗi khoảng này.
_TOUCH_EVERY = timedelta(seconds=30)
_TOTP_KEY = "ops_totp"


@dataclass(frozen=True, slots=True)
class OperatorAccount:
    login: str
    password_hash: str
    totp_secret: str


def account() -> OperatorAccount | None:
    """Tài khoản Operator từ biến môi trường; None khi thiếu một trong ba giá trị."""
    s = get_settings()
    login = s.ops_login.strip().lower()
    password_hash = s.ops_password_hash.get_secret_value().strip()
    secret = s.ops_totp_secret.get_secret_value().replace(" ", "").upper()
    if not (login and password_hash and secret):
        return None
    return OperatorAccount(login, password_hash, secret)


MIN_PASSWORD_LENGTH = 16


@dataclass(frozen=True, slots=True)
class NewAccount:
    login: str
    password_hash: str
    totp_secret: str
    otpauth_uri: str


def new_account(login: str, password: str) -> NewAccount:
    """Giá trị cho OPS_LOGIN, OPS_PASSWORD_HASH, OPS_TOTP_SECRET (lệnh `cli ops-account`).

    Mật khẩu tối thiểu MIN_PASSWORD_LENGTH ký tự: đây là tài khoản quyền cao nhất."""
    name = login.strip().lower()
    if not name:
        raise ValueError("tên đăng nhập trống")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"mật khẩu Operator cần ít nhất {MIN_PASSWORD_LENGTH} ký tự")
    secret = mfa.generate_secret()
    uri = mfa.provisioning_uri(f"{name} (Operator)", secret)
    return NewAccount(name, hash_password(password), secret, uri)


def _check_totp(db: Session, secret: str, code: str, at: datetime) -> bool:
    """Kiểm mã và ghi bước đã dùng (khoá dòng `platform_settings` để hai request song song
    không cùng dùng một mã). Không commit."""
    db.execute(insert(PlatformSetting).values(key=_TOTP_KEY, value={})
               .on_conflict_do_nothing(index_elements=["key"]))
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == _TOTP_KEY)
                    .with_for_update())
    assert row is not None
    last = row.value.get("last_step")
    step = mfa.verify_totp(secret, code, at=at,
                           last_step=last if isinstance(last, int) else None)
    if step is None:
        return False
    row.value = {"last_step": step}
    row.updated_at = at
    return True


def verify_login(db: Session, login: str, password: str, code: str, *,
                 at: datetime | None = None) -> bool:
    """True khi cả tên đăng nhập, mật khẩu và mã TOTP đều đúng. Không commit."""
    acc = account()
    t = at or mfa.now_utc()
    login_ok = acc is not None and hmac.compare_digest(login.strip().lower().encode(),
                                                       acc.login.encode())
    # Luôn chạy argon2 (cả khi tên sai hoặc chưa cấu hình) để thời gian trả lời như nhau.
    password_ok = verify_password(acc.password_hash if acc else None, password)
    if acc is None or not (login_ok and password_ok):
        return False
    return _check_totp(db, acc.totp_secret, code, t)


def create_session(db: Session, login: str, *, ip: str | None, user_agent: str | None,
                   at: datetime | None = None) -> str:
    t = at or mfa.now_utc()
    raw, digest = new_token()
    db.add(OpsSession(token_hash=digest, login=login.strip().lower(),
                      ip=ip if ip and ip != "-" else None,
                      user_agent=(user_agent or "")[:300] or None,
                      last_seen_at=t, expires_at=t + SESSION_MAX))
    db.flush()
    return raw


def resolve_session(db: Session, raw: str, *, at: datetime | None = None) -> OpsSession | None:
    """Phiên còn hiệu lực của tài khoản Operator đang cấu hình; gia hạn thời gian chờ.

    Đổi `OPS_LOGIN` (hoặc xoá tài khoản) làm mọi phiên cũ hết hiệu lực."""
    acc = account()
    if acc is None:
        return None
    t = at or mfa.now_utc()
    row = db.scalar(select(OpsSession).where(OpsSession.token_hash == hash_token(raw),
                                             OpsSession.revoked_at.is_(None),
                                             OpsSession.expires_at > t,
                                             OpsSession.last_seen_at > t - SESSION_IDLE))
    if row is None or row.login != acc.login:
        return None
    if t - row.last_seen_at > _TOUCH_EVERY:
        row.last_seen_at = t
        db.commit()
    return row


def revoke_session(db: Session, raw: str, *, at: datetime | None = None) -> bool:
    result = db.execute(update(OpsSession)
                        .where(OpsSession.token_hash == hash_token(raw),
                               OpsSession.revoked_at.is_(None))
                        .values(revoked_at=at or mfa.now_utc()))
    return bool(result.rowcount)  # type: ignore[attr-defined]
