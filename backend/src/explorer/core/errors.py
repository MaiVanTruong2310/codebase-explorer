"""Lỗi dùng chung."""

from __future__ import annotations


class NotFoundError(Exception):
    """Không tìm thấy, hoặc thuộc tenant khác.

    Hai trường hợp trả về cùng một lỗi để không lộ việc dữ liệu của tenant khác tồn tại.
    """


class InvalidQueryError(ValueError):
    """Tham số truy vấn hợp lệ về kiểu nhưng không dùng được cho truy vấn này (ví dụ hỏi
    file lân cận của một hàm). API trả 400 kèm thông điệp."""
