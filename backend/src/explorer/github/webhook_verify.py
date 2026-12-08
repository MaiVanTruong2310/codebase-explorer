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
    """Chữ ký đúng. Secret rỗng, thiếu header hoặc header có ký tự ngoài ASCII thì luôn sai.
    So sánh dạng bytes: `compare_digest` với `str` chứa ký tự ngoài ASCII ném TypeError (500)."""
    if not secret or not header or not header.startswith(PREFIX):
        return False
    try:
        given = header.encode("ascii")
    except UnicodeEncodeError:
        return False
    return hmac.compare_digest(signature(secret, body).encode("ascii"), given)
