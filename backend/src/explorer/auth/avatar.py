"""Kiểm tra ảnh đại diện tải lên.

Không dùng thư viện xử lý ảnh: chỉ nhận PNG, JPEG, WebP, nhận diện bằng byte đầu của file
(không tin header Content-Type do client gửi) và giới hạn dung lượng. Frontend thu nhỏ ảnh
trước khi gửi nên giới hạn này chỉ là lớp chặn phía máy chủ.
"""

from __future__ import annotations

MAX_AVATAR_BYTES = 256 * 1024


class InvalidAvatarError(ValueError):
    """Ảnh quá lớn, rỗng hoặc không phải PNG/JPEG/WebP."""


def sniff_image_type(data: bytes) -> str | None:
    """Trả `image/png`, `image/jpeg`, `image/webp`; None khi không nhận ra định dạng."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_avatar(data: bytes) -> str:
    """Trả content-type của ảnh hợp lệ, hoặc ném `InvalidAvatarError` kèm lý do."""
    if not data:
        raise InvalidAvatarError("ảnh rỗng")
    if len(data) > MAX_AVATAR_BYTES:
        raise InvalidAvatarError(f"ảnh vượt quá {MAX_AVATAR_BYTES // 1024} KB")
    kind = sniff_image_type(data)
    if kind is None:
        raise InvalidAvatarError("chỉ nhận ảnh PNG, JPEG hoặc WebP")
    return kind
