"""Lỗi dùng chung."""

from __future__ import annotations


class NotFoundError(Exception):
    """Không tìm thấy, hoặc thuộc tenant khác.

    Hai trường hợp trả về cùng một lỗi để không lộ việc dữ liệu của tenant khác tồn tại.
    """


class PlanLimitError(Exception):
    """Gói của workspace không cho phép thao tác này (tính năng, độ sâu, số repo). API trả
    403 kèm thông điệp và mã gói hiện tại để giao diện gợi ý nâng cấp."""

    def __init__(self, message: str, plan: str) -> None:
        super().__init__(message)
        self.plan = plan


class InvalidQueryError(ValueError):
    """Tham số truy vấn hợp lệ về kiểu nhưng không dùng được cho truy vấn này (ví dụ hỏi
    file lân cận của một hàm). API trả 400 kèm thông điệp."""
