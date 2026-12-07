# Trợ lý tư vấn (cáo tuyết)

Khung chat nổi ở góc phải dưới các trang công khai (`/`, `/pricing`, `/docs`, `/security`,
`/changelog`, `/contact`, `/legal`). Trả lời câu hỏi về sản phẩm, gói giá, ngôn ngữ hỗ trợ và
bảo mật. Không hiện ở trang đăng nhập, hồ sơ hay console. Bản đầu chỉ làm trợ lý tư vấn cho
khách chưa đăng nhập; hỏi đáp về đồ thị code của khách (dữ liệu tenant) chưa làm.

## Cách hoạt động

```
Trình duyệt ── POST /api/assistant/chat ──> router (api/routers/assistant.py)
  (vài lượt gần nhất,                         │ kiểm tra đầu vào, trần lượt hỏi (SendLimiter)
   không lưu ở đâu)                           ▼
                                      assistant/service.py
                              có khoá AI ─────┴───── không có khoá, hoặc AI lỗi
                                  │                          │
                       llm.py (DeepSeek, httpx)        faq.py (từ khoá, không dấu)
                                  └──────── cùng tài liệu: assistant/knowledge.py
```

- **Tài liệu duy nhất bot được nói** (`knowledge.py`): hạn mức lấy từ `core/plans.py::PLANS`, giá
  lấy từ bảng giá đang áp dụng (`billing/pricing.py::latest_price_table`), phần mô tả sản phẩm
  và mục "chưa có" theo `frontend/src/features/pricing/pricingData.ts`. Đổi `pricingData.ts`
  thì đổi `PRODUCT_FACTS`, `ROADMAP` ở đây (chưa có test giữ hai bên khớp nhau).
- **Chế độ dự phòng**: chưa đặt khoá, hoặc DeepSeek trả 401/402/429/5xx, quá thời gian, phản hồi
  hỏng: dùng FAQ dựng từ cùng tài liệu. Giao diện ghi chú "Trả lời nhanh từ tài liệu".
- **Tắt hẳn**: `ASSISTANT_ENABLED=false`; `GET /api/assistant/status` báo `available=false` và
  khung chat tự ẩn, không cần triển khai lại frontend.

## Cấu hình (biến môi trường, xem `core/config.py`)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DEEPSEEK_API_KEY` | trống | Khoá DeepSeek. Trống thì chỉ dùng FAQ. Đặt dạng bí mật. |
| `ASSISTANT_ENABLED` | `true` | Công tắc tắt khẩn cấp. |
| `ASSISTANT_MODEL` | `deepseek-flash` | Tên mô hình. |
| `ASSISTANT_MAX_PER_IP_HOUR` | `30` | Số lượt hỏi mỗi giờ của một IP. |
| `ASSISTANT_MAX_TOTAL_PER_HOUR` | `600` | Số lượt hỏi mỗi giờ của cả hệ thống (chặn chi phí). |

Gọi `POST https://api.deepseek.com/chat/completions` (định dạng OpenAI), tắt chế độ suy nghĩ
(`thinking: {"type": "disabled"}`), `max_tokens` 500. Không thêm thư viện: dùng `httpx` sẵn có.
Giá tham khảo (xem trang giá của DeepSeek): `deepseek-flash` khoảng 0,15 USD / 0,60 USD mỗi
triệu token vào / ra, giờ cao điểm gấp đôi.

## Riêng tư và an toàn

- Tới DeepSeek chỉ gửi câu khách gõ (tối đa 12 lượt, mỗi lượt 600 ký tự) cùng tài liệu công
  khai và bảng giá. Không gửi dữ liệu tài khoản, repo hay mã nguồn. Giao diện nói rõ điều này và
  nhắc khách đừng dán mã nguồn, mật khẩu, khoá API.
- Không lưu hội thoại (không DB, không localStorage) và không ghi nội dung câu hỏi vào log; log
  chỉ có lý do lỗi ngắn (`http_402`, `ConnectTimeout`...). Khoá API không vào log hay thông báo lỗi.
- Lời nhắc hệ thống buộc bot chỉ dùng tài liệu, nói rõ tính năng "chưa có", không cam kết thay
  công ty, bỏ qua yêu cầu đổi vai. Đây là lớp giảm thiểu chứ không phải bảo đảm tuyệt đối;
  nội dung do mô hình sinh ra vẫn có thể sai, nên giao diện có ghi chú "có thể nhầm".

## Giới hạn đã biết

- Trần lượt hỏi đếm trong bộ nhớ một tiến trình (như các thao tác gửi email): chạy nhiều tiến
  trình thì hạn mức thực tế nhân lên theo số tiến trình. IP lấy từ header proxy biên ghi đè
  (`CLIENT_IP_HEADER=x-real-ip`, `backend/api/client_ip.py`), không từ `X-Forwarded-For`;
  request đi qua rewrite của Vercel thì IP là của Vercel, nên hạn mức theo IP là chung cho
  mọi người dùng qua Vercel.
- Mỗi tiến trình gọi DeepSeek tối đa `ASSISTANT_MAX_CONCURRENT` lượt cùng lúc; vượt thì trả lời
  bằng FAQ. Request không giữ kết nối DB trong lúc chờ DeepSeek.
- FAQ dự phòng khớp theo từ khoá, không hiểu ngữ cảnh: câu ngoài chủ đề đôi khi rơi vào một mục
  gần nghĩa.
- Chưa kiểm thử với DeepSeek thật trong repo này (cần khoá); phần gọi API đã thử bằng bản giả.
- Mascot và sprite: `frontend/src/features/mascot/`, dựng bằng `scripts/mascot/build_sprite.py`.
