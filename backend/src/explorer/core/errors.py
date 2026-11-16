"""Lỗi dùng chung."""

from __future__ import annotations


class NotFoundError(Exception):
    """Không tìm thấy, hoặc thuộc tenant khác.

    Hai trường hợp trả về cùng một lỗi để không lộ việc dữ liệu của tenant khác tồn tại.
    """
