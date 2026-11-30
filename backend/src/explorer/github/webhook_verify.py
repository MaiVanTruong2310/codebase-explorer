"""Kiểm chữ ký webhook của GitHub (`X-Hub-Signature-256`, HMAC-SHA256 của body thô).

So sánh thời gian hằng (`hmac.compare_digest`). Không ghi body, chữ ký hay secret vào log.
"""

from __future__ import annotations

import hashlib
import hmac

PREFIX = "sha256="


def signature(secret: bytes, body: bytes) -> str:
    return PREFIX + hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify_signature(secret: bytes, body: bytes, header: str | None) -> bool:
    """Chữ ký đúng. Secret rỗng hoặc thiếu header thì luôn sai."""
    if not secret or not header or not header.startswith(PREFIX):
        return False
    return hmac.compare_digest(signature(secret, body), header)
