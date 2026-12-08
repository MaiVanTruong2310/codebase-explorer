"""Đọc nhiều câu SELECT trên cùng một ảnh chụp của DB.

Mức mặc định READ COMMITTED cho mỗi câu lệnh một ảnh chụp riêng: truy vấn gồm nhiều câu nối
tiếp (trace, graph, tests_for) mà lần quét lại commit đúng giữa chừng thì trả đồ thị hay
đường đi pha trộn hai commit. REPEATABLE READ cho cả giao dịch một ảnh chụp duy nhất.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

REPEATABLE_READ = "REPEATABLE READ"


def repeatable_read(session: Session) -> None:
    """Bảo đảm các câu lệnh tiếp theo của `session` chạy trong giao dịch REPEATABLE READ.

    Mức cô lập chỉ đặt được lúc giao dịch bắt đầu. Giao dịch đang mở (thường do bước xác thực
    đọc phiên) được commit để đóng lại rồi mở giao dịch mới ở mức này; nếu `session` còn thay
    đổi chưa flush hoặc đang ở savepoint thì giữ nguyên, không commit hộ người gọi (khi đó
    đọc vẫn đúng như trước, chỉ không có ảnh chụp chung)."""
    if session.new or session.dirty or session.deleted or session.in_nested_transaction():
        return
    if session.in_transaction():
        session.commit()
    session.connection(execution_options={"isolation_level": REPEATABLE_READ})
