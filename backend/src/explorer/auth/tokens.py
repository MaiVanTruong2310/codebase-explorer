"""Token ngẫu nhiên cho phiên và lời mời. DB chỉ lưu SHA-256 của token.

Token có 256 bit ngẫu nhiên nên SHA-256 là đủ (không cần hàm băm chậm như mật khẩu): không
thể dò ngược từ hash, và lộ bảng hash cũng không dùng được để đăng nhập.
"""

from __future__ import annotations

import hashlib
import secrets


def new_token() -> tuple[str, bytes]:
    """Trả (token gốc để đưa cho người dùng, hash để lưu DB)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> bytes:
    return hashlib.sha256(raw.encode("utf-8")).digest()
