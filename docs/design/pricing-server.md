# Bảng giá lưu ở server

## Vấn đề

Trước đây bảng giá Operator (`/ops/pricing`) chỉ nằm trong `localStorage` của trình duyệt. Hệ
quả: giá "phát hành" không bền (đổi trình duyệt/thiết bị, hoặc xoá dữ liệu site là mất), mỗi
trình duyệt một kiểu, khách mới vào `/pricing` luôn thấy giá mặc định, và số tiền nâng gói thật
lại lấy từ hằng số backend — nên giá Operator chỉnh không tới được ai.

## Cách làm

- Lưu ở bảng `platform_settings` (dòng `pricing`), như chế độ bảo trì — không cần migration mới.
  Giá trị JSON: `{"versions": [{"version", "prices": {"pro": {"monthly","annual"}, "teams": {...}},
  "note", "published_at"}]}`.
- `billing/pricing.py`: đọc (`read_versions`, `latest_version`), tính bảng giá đang áp dụng
  (`latest_price_table`), kiểm tra và phát hành (`validate_table`, `publish`). Chưa phát hành lần
  nào, hoặc dữ liệu hỏng, thì trả phiên bản mặc định dựng từ `core/plans.py::PAID_PLAN_PRICES_VND`
  (không ghi gì vào DB).
- API (trong `api/routers/ops.py`):
  - `GET /api/pricing` — công khai, trả phiên bản mới nhất; trang `/pricing` và đăng ký đọc.
  - `GET /api/ops/pricing` — Operator (khoá `X-Ops-Key`), trả toàn bộ lịch sử, mới nhất trước.
  - `POST /api/ops/pricing {prices, note}` — Operator, phát hành phiên bản mới, ghi nhật ký
    `platform.pricing_published`.
- Số tiền nâng gói: `billing/plan_requests.create` truyền `pricing.latest_price_table(db)` vào
  `core/plans.py::upgrade_amount_vnd`, nên mã VietQR dùng đúng giá Operator đã phát hành. Số tiền
  vẫn được chốt vào `plan_requests.amount_vnd` lúc tạo yêu cầu (phát hành giá mới sau đó không
  đổi yêu cầu đang chờ).
- Frontend `features/pricing/priceBook.ts`: `useLatestPrices` đọc `/api/pricing` qua React Query,
  có cache trong bộ nhớ để các hàm không phải hook (`latestPriceVersion`, `priceVersionOf` ở
  `authStore`, `platformMetrics`) vẫn đọc được. Trang Operator phát hành qua `usePublishPrice`
  kèm khoá, lịch sử qua `useOpsPricingHistory`.

## Giới hạn

- Giá mặc định (phiên bản đầu) vẫn là hằng số `core/plans.py`, và có test kiểm tra khớp
  `frontend/.../pricingData.ts`. Khi đã phát hành phiên bản mới thì giá mới đè lên.
- "Grandfathering" theo phiên bản (workspace giữ giá lúc đăng ký) ở phía Operator dashboard chỉ
  là ước tính demo trên dữ liệu client; hệ thống thật chốt số tiền ở `plan_requests.amount_vnd`.
- Trong lúc bảo trì, `GET /api/pricing` bị chặn (503) như mọi API khác; giao diện tự lùi về giá
  mặc định đóng gói sẵn.
- Chưa có ô "lưu nháp" bền: form sửa giá là trạng thái cục bộ, chỉ `Phát hành` mới ghi server.
