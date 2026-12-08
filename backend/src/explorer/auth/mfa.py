"""Xác thực 2 lớp bằng ứng dụng Authenticator (TOTP, RFC 6238).

Microsoft Authenticator, Google Authenticator, 1Password, Authy... đều đọc cùng một chuẩn,
nên chỉ cần một cơ chế. Thông số chọn để mọi ứng dụng đọc được: SHA-1, 6 chữ số, chu kỳ 30
giây (Google Authenticator bỏ qua `algorithm`/`digits` ở một số phiên bản, nên không dùng
SHA-256 hay 8 chữ số).

Quy tắc:

- Secret 20 byte ngẫu nhiên, lưu mã hoá AES-GCM với AAD là `user_id` (chép ciphertext sang
  tài khoản khác thì giải mã lỗi). Khoá ở `MFA_ENCRYPTION_KEY` (core/config.py).
- Chấp nhận lệch đồng hồ ±1 bước. Mã có bước nhỏ hơn hoặc bằng bước đã dùng bị từ chối, nên
  một mã chỉ dùng được một lần (người nhìn trộm không dùng lại được). Dòng `user_mfa` được
  khoá (FOR UPDATE) khi kiểm mã để hai request song song không cùng dùng một mã.
- 10 mã khôi phục, mỗi mã 10 ký tự Base32 (50 bit), chỉ lưu SHA-256, dùng một lần.
- Đăng nhập dở dang (đã qua mật khẩu hoặc GitHub/Google) là một `MfaChallenge` sống 5 phút,
  bị huỷ sau 5 lần nhập sai.
- Không ghi mã, secret hay URI `otpauth://` vào log hay audit.

Các hàm ở đây không commit; router commit sau khi ghi audit.
Thiết kế: docs/design/mfa-totp-plan.md.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote, urlencode

import segno
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import MfaChallenge, MfaRecoveryCode, User, UserMfa
from .tokens import hash_token, new_token

ISSUER = "Codebase Explorer"
TOTP_DIGITS = 6
TOTP_PERIOD = 30
TOTP_WINDOW = 1  # số bước lệch cho phép mỗi phía
SECRET_BYTES = 20
SETUP_TTL = timedelta(minutes=10)
CHALLENGE_TTL = timedelta(minutes=5)
CHALLENGE_MAX_ATTEMPTS = 5
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_LENGTH = 10
MFA_COOKIE = "cbx_mfa"
MFA_COOKIE_PATH = "/api/auth/mfa"

_B32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
# Khoá dùng khi chạy cục bộ mà chưa đặt MFA_ENCRYPTION_KEY. Ai cũng biết khoá này, nên chỉ
# dùng khi dev_auth_fallback bật (lúc đó ai cũng vào được tài khoản test với quyền admin).
_DEV_KEY = hashlib.sha256(b"codebase-explorer/dev-only/mfa-encryption-key").digest()

SecondFactor = Literal["totp", "recovery"]


class MfaError(Exception):
    """Lỗi nghiệp vụ MFA. `code` là mã ổn định để giao diện hiện thông báo phù hợp."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class MfaUnavailableError(MfaError):
    """Máy chủ chưa cấu hình khoá mã hoá (bản triển khai thiếu MFA_ENCRYPTION_KEY)."""

    def __init__(self) -> None:
        super().__init__("mfa_unavailable", "máy chủ chưa cấu hình xác thực 2 lớp")


def now_utc() -> datetime:
    return datetime.now(UTC)


# --- TOTP (RFC 4226 / RFC 6238) ---

def generate_secret() -> str:
    """Secret Base32 không có dấu `=` (dạng ứng dụng Authenticator đọc được)."""
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")


def _secret_bytes(secret: str) -> bytes:
    cleaned = secret.replace(" ", "").upper()
    return base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))


def hotp(key: bytes, counter: int, digits: int = TOTP_DIGITS) -> str:
    """HOTP với HMAC-SHA1 (RFC 4226 mục 5.3)."""
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def time_step(at: datetime) -> int:
    return int(at.timestamp()) // TOTP_PERIOD


def totp_at(secret: str, step: int) -> str:
    return hotp(_secret_bytes(secret), step)


def normalize_code(code: str) -> str | None:
    """Mã 6 số người dùng nhập (cho phép dấu cách giữa các số); None nếu sai dạng."""
    cleaned = "".join(code.split())
    if len(cleaned) != TOTP_DIGITS or not cleaned.isascii() or not cleaned.isdigit():
        return None
    return cleaned


def verify_totp(secret: str, code: str, *, at: datetime, last_step: int | None) -> int | None:
    """Bước thời gian khớp với `code` trong cửa sổ ±TOTP_WINDOW, hoặc None.

    Bước khớp phải lớn hơn `last_step`: mã đã dùng (hoặc mã cũ hơn) bị từ chối. Mọi bước
    trong cửa sổ đều được so (không dừng sớm) để thời gian trả lời không lộ bước nào khớp."""
    normalized = normalize_code(code)
    if normalized is None:
        return None
    key = _secret_bytes(secret)
    current = time_step(at)
    matched: int | None = None
    for step in range(current - TOTP_WINDOW, current + TOTP_WINDOW + 1):
        if hmac.compare_digest(hotp(key, step), normalized) and matched is None:
            matched = step
    if matched is None or (last_step is not None and matched <= last_step):
        return None
    return matched


def provisioning_uri(email: str, secret: str) -> str:
    """URI `otpauth://` để ứng dụng Authenticator thêm tài khoản (định dạng Key Uri của
    Google Authenticator, Microsoft Authenticator đọc cùng định dạng)."""
    # Giữ nguyên dấu ":" giữa issuer và tài khoản như ví dụ của đặc tả Key Uri.
    label = quote(f"{ISSUER}:{email}", safe="@:")
    params = urlencode({"secret": secret, "issuer": ISSUER, "algorithm": "SHA1",
                        "digits": TOTP_DIGITS, "period": TOTP_PERIOD}, quote_via=quote)
    return f"otpauth://totp/{label}?{params}"


def qr_data_uri(uri: str) -> str:
    """Ảnh QR dạng `data:image/svg+xml`, nền trắng để quét được cả khi giao diện tối."""
    return str(segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#000",
                                                       light="#fff"))


# --- Mã hoá secret ---

def new_encryption_key() -> str:
    """Khoá mới cho MFA_ENCRYPTION_KEY (32 byte, base64)."""
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")


def _key() -> bytes | None:
    settings = get_settings()
    raw = settings.mfa_encryption_key.get_secret_value().strip()
    if raw:
        key = base64.b64decode(raw, validate=True)
        if len(key) != 32:
            raise ValueError("MFA_ENCRYPTION_KEY phải là 32 byte dạng base64")
        return key
    return _DEV_KEY if settings.dev_fallback_active else None


def is_available() -> bool:
    """Máy chủ có khoá mã hoá để bật và kiểm MFA không."""
    return _key() is not None


def _require_key() -> bytes:
    key = _key()
    if key is None:
        raise MfaUnavailableError()
    return key


def _encrypt(user_id: uuid.UUID, secret: str) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    return AESGCM(_require_key()).encrypt(nonce, secret.encode("ascii"), user_id.bytes), nonce


def _decrypt(row: UserMfa) -> str:
    return _decrypt_raw(row.user_id, row.secret_nonce, row.secret_ciphertext)


def _decrypt_raw(user_id: uuid.UUID, nonce: bytes, ciphertext: bytes) -> str:
    try:
        plain = AESGCM(_require_key()).decrypt(nonce, ciphertext, user_id.bytes)
    except InvalidTag as exc:
        # Sai khoá (đổi MFA_ENCRYPTION_KEY mà chưa mã hoá lại) hoặc dữ liệu bị sửa.
        raise MfaError("mfa_key_mismatch", "không giải mã được secret xác thực 2 lớp") from exc
    return plain.decode("ascii")


# --- Trạng thái MFA của tài khoản ---

def _row(db: Session, user_id: uuid.UUID, *, lock: bool = False) -> UserMfa | None:
    stmt = select(UserMfa).where(UserMfa.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def is_enabled(db: Session, user_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(func.count()).select_from(UserMfa)
                          .where(UserMfa.user_id == user_id, UserMfa.enabled_at.is_not(None))))


@dataclass(frozen=True, slots=True)
class MfaStatus:
    enabled: bool
    enabled_at: datetime | None
    recovery_codes_left: int


def status_of(db: Session, user_id: uuid.UUID) -> MfaStatus:
    row = _row(db, user_id)
    enabled_at = row.enabled_at if row is not None else None
    left = recovery_codes_left(db, user_id) if enabled_at is not None else 0
    return MfaStatus(enabled_at is not None, enabled_at, left)


@dataclass(frozen=True, slots=True)
class SetupInfo:
    secret: str
    otpauth_uri: str
    expires_at: datetime


def start_setup(db: Session, user: User, *, at: datetime | None = None) -> SetupInfo:
    """Tạo (hoặc thay) bản thiết lập chưa xác nhận. MFA đang bật thì phải tắt trước."""
    t = at or now_utc()
    row = _row(db, user.id, lock=True)
    if row is not None and row.enabled_at is not None:
        raise MfaError("mfa_already_enabled", "xác thực 2 lớp đang bật")
    secret = generate_secret()
    ciphertext, nonce = _encrypt(user.id, secret)
    if row is None:
        row = UserMfa(user_id=user.id)
        db.add(row)
    row.secret_ciphertext = ciphertext
    row.secret_nonce = nonce
    row.key_version = get_settings().mfa_key_version
    row.setup_expires_at = t + SETUP_TTL
    row.last_used_step = None
    db.flush()
    return SetupInfo(secret, provisioning_uri(user.email, secret), t + SETUP_TTL)


def confirm_setup(db: Session, user: User, code: str, *, at: datetime | None = None) -> list[str]:
    """Bật MFA khi mã đầu tiên đúng (chứng minh ứng dụng đã thêm đúng secret). Trả bộ mã khôi
    phục mới, chỉ hiện một lần."""
    t = at or now_utc()
    row = _row(db, user.id, lock=True)
    if row is not None and row.enabled_at is not None:
        raise MfaError("mfa_already_enabled", "xác thực 2 lớp đang bật")
    if row is None or row.setup_expires_at is None or row.setup_expires_at <= t:
        raise MfaError("mfa_setup_expired", "phiên thiết lập đã hết hạn, hãy bắt đầu lại")
    step = verify_totp(_decrypt(row), code, at=t, last_step=row.last_used_step)
    if step is None:
        raise MfaError("mfa_invalid_code", "mã xác thực không đúng")
    row.enabled_at = t
    row.setup_expires_at = None
    row.last_used_step = step
    return _replace_recovery_codes(db, user.id)


def start_device_change(db: Session, user: User, *, at: datetime | None = None) -> SetupInfo:
    """Đổi thiết bị khi MFA đang bật: tạo secret mới chờ xác nhận, secret cũ vẫn dùng được.
    Người gọi phải kiểm mật khẩu và mã cũ (hoặc mã khôi phục) trước."""
    t = at or now_utc()
    row = _row(db, user.id, lock=True)
    if row is None or row.enabled_at is None:
        raise MfaError("mfa_not_enabled", "xác thực 2 lớp chưa bật")
    secret = generate_secret()
    row.pending_ciphertext, row.pending_nonce = _encrypt(user.id, secret)
    row.setup_expires_at = t + SETUP_TTL
    db.flush()
    return SetupInfo(secret, provisioning_uri(user.email, secret), t + SETUP_TTL)


def confirm_device_change(db: Session, user: User, code: str, *,
                          at: datetime | None = None) -> list[str]:
    """Mã đầu tiên từ thiết bị mới đúng thì secret mới thay secret cũ. Trả bộ mã khôi phục
    mới (bộ cũ có thể nằm cùng chỗ với thiết bị cũ)."""
    t = at or now_utc()
    row = _row(db, user.id, lock=True)
    if row is None or row.enabled_at is None:
        raise MfaError("mfa_not_enabled", "xác thực 2 lớp chưa bật")
    if (row.pending_ciphertext is None or row.pending_nonce is None
            or row.setup_expires_at is None or row.setup_expires_at <= t):
        raise MfaError("mfa_setup_expired", "phiên đổi thiết bị đã hết hạn, hãy bắt đầu lại")
    secret = _decrypt_raw(user.id, row.pending_nonce, row.pending_ciphertext)
    step = verify_totp(secret, code, at=t, last_step=None)
    if step is None:
        raise MfaError("mfa_invalid_code", "mã xác thực không đúng")
    row.secret_ciphertext, row.secret_nonce = row.pending_ciphertext, row.pending_nonce
    row.key_version = get_settings().mfa_key_version
    row.pending_ciphertext = row.pending_nonce = None
    row.setup_expires_at = None
    row.last_used_step = step
    return _replace_recovery_codes(db, user.id)


def disable(db: Session, user_id: uuid.UUID) -> bool:
    """Xoá secret và mã khôi phục. False nếu MFA vốn không bật: kể cả khi chỉ có bản ghi
    đang thiết lập dở (chưa xác nhận mã, `enabled_at` trống), để người gọi không thu hồi phiên
    hay ghi nhật ký "đã gỡ MFA" cho một MFA chưa từng bật."""
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id))
    removed = db.execute(delete(UserMfa).where(UserMfa.user_id == user_id)
                         .returning(UserMfa.enabled_at)).scalars().all()
    db.execute(delete(MfaChallenge).where(MfaChallenge.user_id == user_id))
    return any(enabled_at is not None for enabled_at in removed)


# --- Mã khôi phục ---

def _new_recovery_code() -> str:
    return "".join(secrets.choice(_B32_ALPHABET) for _ in range(RECOVERY_CODE_LENGTH))


def format_recovery_code(code: str) -> str:
    half = RECOVERY_CODE_LENGTH // 2
    return f"{code[:half]}-{code[half:]}"


def normalize_recovery_code(code: str) -> str | None:
    cleaned = "".join(code.split()).replace("-", "").upper()
    if len(cleaned) != RECOVERY_CODE_LENGTH or any(c not in _B32_ALPHABET for c in cleaned):
        return None
    return cleaned


def _replace_recovery_codes(db: Session, user_id: uuid.UUID) -> list[str]:
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id))
    codes = {_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)}
    while len(codes) < RECOVERY_CODE_COUNT:
        codes.add(_new_recovery_code())
    for code in codes:
        db.add(MfaRecoveryCode(user_id=user_id, code_hash=hash_token(code)))
    db.flush()
    return [format_recovery_code(c) for c in sorted(codes)]


def regenerate_recovery_codes(db: Session, user_id: uuid.UUID) -> list[str]:
    """Bộ mã mới, huỷ bộ cũ. Gọi sau khi đã kiểm mã TOTP (`check_second_factor`)."""
    if not is_enabled(db, user_id):
        raise MfaError("mfa_not_enabled", "xác thực 2 lớp chưa bật")
    return _replace_recovery_codes(db, user_id)


def recovery_codes_left(db: Session, user_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(MfaRecoveryCode)
                         .where(MfaRecoveryCode.user_id == user_id,
                                MfaRecoveryCode.used_at.is_(None))) or 0)


# --- Kiểm bước 2 ---

def check_second_factor(db: Session, user_id: uuid.UUID, *, code: str | None = None,
                        recovery_code: str | None = None,
                        at: datetime | None = None) -> SecondFactor | None:
    """Kiểm mã TOTP hoặc mã khôi phục của tài khoản đã bật MFA. Đúng thì ghi nhận (bước đã
    dùng, hoặc đánh dấu mã khôi phục đã dùng) và trả loại mã; sai trả None."""
    t = at or now_utc()
    row = _row(db, user_id, lock=True)
    if row is None or row.enabled_at is None:
        return None
    if code is not None:
        step = verify_totp(_decrypt(row), code, at=t, last_step=row.last_used_step)
        if step is None:
            return None
        row.last_used_step = step
        return "totp"
    if recovery_code is not None:
        normalized = normalize_recovery_code(recovery_code)
        if normalized is None:
            return None
        found = db.scalar(select(MfaRecoveryCode)
                          .where(MfaRecoveryCode.user_id == user_id,
                                 MfaRecoveryCode.code_hash == hash_token(normalized),
                                 MfaRecoveryCode.used_at.is_(None))
                          .with_for_update())
        if found is None:
            return None
        found.used_at = t
        return "recovery"
    return None


# --- Đăng nhập dở dang ---

def create_challenge(db: Session, user: User, *, method: str, remember: bool,
                     tenant_id: uuid.UUID | None = None,
                     at: datetime | None = None) -> str:
    """Tạo bước chờ mã sau khi đã qua mật khẩu hoặc GitHub/Google; trả token cho cookie."""
    _require_key()
    t = at or now_utc()
    # Bỏ các bước chờ cũ của tài khoản: mỗi lần đăng nhập chỉ một bước chờ còn hiệu lực.
    db.execute(delete(MfaChallenge).where(MfaChallenge.user_id == user.id))
    raw, digest = new_token()
    db.add(MfaChallenge(token_hash=digest, user_id=user.id, tenant_id=tenant_id, method=method,
                        remember=remember, attempts=0, expires_at=t + CHALLENGE_TTL))
    db.flush()
    return raw


def find_challenge(db: Session, raw: str, *, at: datetime | None = None) -> MfaChallenge | None:
    """Bước chờ còn hiệu lực (chưa dùng, chưa hết hạn, chưa bị huỷ), đã khoá dòng."""
    t = at or now_utc()
    return db.scalar(select(MfaChallenge)
                     .where(MfaChallenge.token_hash == hash_token(raw),
                            MfaChallenge.consumed_at.is_(None),
                            MfaChallenge.expires_at > t)
                     .with_for_update())


def fail_challenge(challenge: MfaChallenge, *, at: datetime | None = None) -> bool:
    """Ghi một lần nhập sai; True khi bước chờ vừa bị huỷ vì sai quá số lần."""
    challenge.attempts += 1
    if challenge.attempts >= CHALLENGE_MAX_ATTEMPTS:
        challenge.consumed_at = at or now_utc()
        return True
    return False


def consume_challenge(challenge: MfaChallenge, *, at: datetime | None = None) -> None:
    challenge.consumed_at = at or now_utc()
