"""Trợ lý tư vấn (cáo tuyết) trên trang công khai: trả lời về sản phẩm, gói giá, cách bắt đầu.

- `knowledge.py`: tài liệu duy nhất bot được phép nói, dựng từ hạn mức và giá đang áp dụng.
- `faq.py`: trả lời dự phòng theo từ khoá, chạy khi chưa có khoá AI hoặc AI lỗi.
- `llm.py`: gọi API DeepSeek bằng httpx (không thêm thư viện).
- `service.py`: ghép các phần trên thành một câu trả lời.

Không lưu nội dung hội thoại (không DB, không log nội dung): backend không giữ trạng thái, giao
diện gửi kèm vài lượt gần nhất mỗi lần hỏi.
"""
