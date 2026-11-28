"""Khoá Operator cho API /api/ops.

Khoá gốc: 256 bit ngẫu nhiên, chỉ hiện một lần khi tạo (`python -m explorer.cli ops-key`).
Máy chủ chỉ giữ SHA-256 dạng hex (biến môi trường `OPS_KEY_SHA256`). Khoá đủ dài và ngẫu
nhiên nên SHA-256 một vòng là đủ, không cần hàm băm chậm như mật khẩu người dùng.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets


def new_key() -> str:
    return secrets.token_urlsafe(32)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def key_matches(raw: str | None, expected_sha256: str) -> bool:
    """So sánh thời gian không đổi. `expected_sha256` rỗng (chưa cấu hình) thì luôn sai."""
    if not raw or not expected_sha256:
        return False
    return hmac.compare_digest(hash_key(raw), expected_sha256.strip().lower())
