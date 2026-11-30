"""Phần thuần của xác thực 2 lớp (auth/mfa.py): TOTP, URI, mã khôi phục, mã hoá secret.

Không cần DB. Luồng đầy đủ qua API nằm ở tests/integration/test_mfa_api.py.
"""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from explorer.auth import mfa
from explorer.core.config import get_settings
from explorer.store.models import UserMfa

# RFC 6238 phụ lục B, bản SHA-1: secret là chuỗi ASCII "12345678901234567890".
RFC_KEY = b"12345678901234567890"
RFC_SECRET = base64.b32encode(RFC_KEY).decode().rstrip("=")
RFC_VECTORS = [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
]


def _at(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


@pytest.mark.parametrize(("seconds", "expected"), RFC_VECTORS)
def test_rfc6238_vectors(seconds: int, expected: str) -> None:
    step = mfa.time_step(_at(seconds))
    assert mfa.hotp(RFC_KEY, step, digits=8) == expected
    # 6 chữ số (thông số dùng thật) là 6 số cuối của bản 8 chữ số.
    assert mfa.totp_at(RFC_SECRET, step) == expected[-6:]


def test_verify_window_and_replay() -> None:
    at = _at(1_700_000_000)
    step = mfa.time_step(at)
    for delta in (-1, 0, 1):
        code = mfa.totp_at(RFC_SECRET, step + delta)
        assert mfa.verify_totp(RFC_SECRET, code, at=at, last_step=None) == step + delta
    for delta in (-2, 2):
        code = mfa.totp_at(RFC_SECRET, step + delta)
        assert mfa.verify_totp(RFC_SECRET, code, at=at, last_step=None) is None
    current = mfa.totp_at(RFC_SECRET, step)
    # Mã đã dùng (hoặc cũ hơn mã đã dùng) bị từ chối.
    assert mfa.verify_totp(RFC_SECRET, current, at=at, last_step=step) is None
    older = mfa.totp_at(RFC_SECRET, step - 1)
    assert mfa.verify_totp(RFC_SECRET, older, at=at, last_step=step - 1) is None
    newer = mfa.totp_at(RFC_SECRET, step + 1)
    assert mfa.verify_totp(RFC_SECRET, newer, at=at, last_step=step) == step + 1


def test_code_format() -> None:
    at = _at(1_700_000_000)
    code = mfa.totp_at(RFC_SECRET, mfa.time_step(at))
    spaced = f"{code[:3]} {code[3:]}"
    assert mfa.verify_totp(RFC_SECRET, spaced, at=at, last_step=None) is not None
    for bad in ("", "12345", "1234567", "abcdef", "١٢٣٤٥٦"):
        assert mfa.normalize_code(bad) is None


def test_generate_secret_and_uri() -> None:
    secret = mfa.generate_secret()
    assert len(base64.b32decode(secret + "=" * (-len(secret) % 8))) == mfa.SECRET_BYTES
    assert "=" not in secret and secret != mfa.generate_secret()
    uri = mfa.provisioning_uri("an@acme.vn", secret)
    parts = urlsplit(uri)
    assert parts.scheme == "otpauth" and parts.netloc == "totp"
    assert parts.path == "/Codebase%20Explorer:an@acme.vn"
    params = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert params == {"secret": secret, "issuer": "Codebase Explorer", "algorithm": "SHA1",
                      "digits": "6", "period": "30"}
    assert mfa.qr_data_uri(uri).startswith("data:image/svg+xml")


def test_recovery_code_format() -> None:
    raw = "ABCDE23456"
    shown = mfa.format_recovery_code(raw)
    assert shown == "ABCDE-23456"
    assert mfa.normalize_recovery_code(shown) == raw
    assert mfa.normalize_recovery_code(" abcde 23456 ") == raw
    for bad in ("ABCDE-2345", "ABCDE-23451", "ABCDE-2345!", ""):
        assert mfa.normalize_recovery_code(bad) is None  # 1 và ! không thuộc Base32


def test_encryption_binds_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "mfa_encryption_key",
                        SecretStr(mfa.new_encryption_key()))
    owner = uuid.uuid4()
    ciphertext, nonce = mfa._encrypt(owner, RFC_SECRET)
    assert RFC_SECRET.encode() not in ciphertext
    row = UserMfa(user_id=owner, secret_ciphertext=ciphertext, secret_nonce=nonce)
    assert mfa._decrypt(row) == RFC_SECRET
    # Chép ciphertext sang tài khoản khác thì không giải mã được (AAD là user_id).
    stolen = UserMfa(user_id=uuid.uuid4(), secret_ciphertext=ciphertext, secret_nonce=nonce)
    with pytest.raises(mfa.MfaError):
        mfa._decrypt(stolen)
    # Đổi khoá mà chưa mã hoá lại: báo lỗi rõ ràng, không trả secret sai.
    monkeypatch.setattr(get_settings(), "mfa_encryption_key",
                        SecretStr(mfa.new_encryption_key()))
    with pytest.raises(mfa.MfaError):
        mfa._decrypt(row)


def test_key_availability(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(""))
    monkeypatch.setattr(settings, "dev_auth_fallback", True)
    assert mfa.is_available()  # máy dev dùng khoá dev
    monkeypatch.setattr(settings, "dev_auth_fallback", False)
    assert not mfa.is_available()  # bản triển khai thiếu khoá thì tắt MFA
    with pytest.raises(mfa.MfaUnavailableError):
        mfa._encrypt(uuid.uuid4(), RFC_SECRET)
    monkeypatch.setattr(settings, "mfa_encryption_key",
                        SecretStr(base64.b64encode(b"short").decode()))
    with pytest.raises(ValueError):
        mfa.is_available()
