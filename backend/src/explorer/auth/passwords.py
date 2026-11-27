"""Băm và kiểm tra mật khẩu bằng argon2id (tham số mặc định của argon2-cffi)."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LENGTH = 8
# Giới hạn trên để một request không bắt server băm chuỗi rất dài.
MAX_LENGTH = 256

_hasher = PasswordHasher()
# Hash của một mật khẩu giả: khi email không tồn tại vẫn chạy verify một lần, để thời gian trả
# lời không cho biết email có tài khoản hay không.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


class WeakPasswordError(ValueError):
    pass


def check_policy(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise WeakPasswordError(f"mật khẩu phải có ít nhất {MIN_LENGTH} ký tự")
    if len(password) > MAX_LENGTH:
        raise WeakPasswordError(f"mật khẩu dài tối đa {MAX_LENGTH} ký tự")


def hash_password(password: str) -> str:
    check_policy(password)
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Sai mật khẩu, hash hỏng hoặc tài khoản không có mật khẩu đều trả False."""
    if len(password) > MAX_LENGTH:
        return False
    try:
        ok = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError, UnicodeError):
        # UnicodeError: hash hỏng có ký tự ngoài ASCII (argon2 mã hoá hash bằng ASCII).
        return False
    return ok and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
