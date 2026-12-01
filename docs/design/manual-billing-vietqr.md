# Nâng gói bằng chuyển khoản VietQR, Operator duyệt

## Vấn đề

`PUT /api/tenant/plan` cho owner tự đổi sang bất kỳ gói nào và có hiệu lực ngay, kể cả gói trả
phí, dù hệ thống chưa thu tiền.

## Cách làm

- `PUT /api/tenant/plan` chỉ còn cho **hạ gói** (hoặc giữ nguyên). Nâng gói trả `402`. Hạ gói
  cũng huỷ yêu cầu nâng gói đang chờ, vì số tiền của yêu cầu đó tính theo gói cũ.
- Owner tạo yêu cầu: `POST /api/tenant/plan-requests {plan, cycle, seats}`. Backend chốt số tiền
  theo bảng giá đang áp dụng (`billing/pricing.py::latest_price_table`, mặc định lấy từ
  `core/plans.py::PAID_PLAN_PRICES_VND`), sinh mã nội dung `CEX` + 8 ký tự, rồi trả mã VietQR.
  Mỗi workspace có tối đa một yêu cầu đang chờ. Owner huỷ được yêu cầu của mình.
- Operator dùng khoá `X-Ops-Key` để duyệt hoặc từ chối: `GET /api/ops/plan-requests`, rồi
  `POST /api/ops/plan-requests/{id}/approve|reject`. Duyệt sẽ đổi `tenants.plan` trong cùng
  giao dịch (có khoá dòng tenant) và ghi nhật ký `billing.*` cùng `workspace.plan_changed`.
- Giao diện: owner dùng `/console/billing`, Operator dùng `/ops/plan-requests`.

## Vì sao tự tạo mã VietQR

- https://vietqr.vn/qr-create chỉ là form nhập tay. Trang này không công khai API, và mục
  "Tài liệu API" trên trang không dẫn tới đâu (kiểm tra ngày 2026-11-30).
- API `POST https://api.vietqr.io/v2/generate` cần client id và API key. Theo thông báo của
  vietqr.io, API này ngừng chạy từ 01/01/2027.
- Link ảnh `img.vietqr.io/image/<BIN>-<STK>-<template>.svg?amount=&addInfo=` không cần khoá,
  nhưng mỗi lần mở trang lại gửi số tài khoản và số tiền tới dịch vụ ngoài, và bị giới hạn 10
  lượt mỗi 10 giây theo IP.
- VietQR là chuẩn công khai (NAPAS 247, dựa trên EMVCo Merchant-Presented QR).
  `billing/vietqr.py` tự ghép chuỗi TLV và CRC-16/CCITT, rồi vẽ ảnh QR bằng `segno`. Thư viện
  này đã có trong repo, nên không cần thêm thư viện mới và không gọi mạng.

## Cấu hình

Tài khoản nhận tiền (`billing/payee.py`) được đọc theo thứ tự:

1. Operator nhập ở trang `/ops/plan-requests` (thẻ "Tài khoản nhận tiền"), qua API
   `GET|PUT|DELETE /api/ops/billing-payee`. Giá trị lưu ở dòng `billing_payee` của bảng
   `platform_settings`, có hiệu lực ngay và không cần triển khai lại. Backend kiểm tra BIN và
   số tài khoản trước khi lưu. Nhật ký `platform.billing_payee_updated` chỉ ghi 4 số cuối.
2. Biến môi trường `BILLING_BANK_BIN` (6 số), `BILLING_ACCOUNT_NO`, `BILLING_ACCOUNT_NAME`,
   `BILLING_BANK_NAME`.

Nếu cả hai đều thiếu thì tạo yêu cầu trả `503 billing_unavailable`. `GET /api/tenant/billing`
(`{available}`) cho trang `/console/billing` biết trước, để trang báo và khoá nút tạo mã. Các
API duyệt cần phiên Operator hoặc `OPS_KEY_SHA256`.

## Kỳ hạn và gia hạn (`billing/period.py`, migration `0021_plan_period`)

- Khi Operator duyệt, workspace nhận một kỳ 1 hoặc 12 tháng theo lịch. Các cột trên `tenants`:
  `plan_started_at` (ngày đăng ký gói), `plan_expires_at`, `plan_cycle`, `plan_seats`.
  `plan_requests.period_start` và `period_end` ghi kỳ đã cấp.
- Gia hạn là một yêu cầu cho chính gói đang dùng (`kind = renewal`). Nếu gói còn hạn hoặc đang
  trong thời gian ân hạn, kỳ mới nối tiếp ngày hết hạn cũ, nên gia hạn sớm không mất ngày.
  Ngày đăng ký gói giữ nguyên qua các lần gia hạn.
- Nâng gói giữa kỳ (ví dụ Pro lên Teams) mở kỳ mới ngay lúc duyệt. Phần còn lại của kỳ cũ
  không được quy đổi.
- Quá `plan_expires_at` + 3 ngày ân hạn thì workspace về Starter và ghi nhật ký
  `workspace.plan_expired`. Repo và thành viên vẫn được giữ.
  - Việc hạ gói xảy ra ở request kế tiếp của workspace (`api/deps.py::get_principal`).
  - Lệnh `python -m explorer.cli expire-plans` quét mọi workspace quá hạn; cần chạy định kỳ
    bằng cron, vì chưa có tiến trình nền.
- Workspace trả phí có từ trước migration này có `plan_expires_at` NULL, nên không tự hết hạn.
- Giao diện:
  - `/console/billing` hiện ngày đăng ký, ngày hết hạn, số ngày còn lại, hạn chót gia hạn,
    nút gia hạn và kỳ đã cấp trong lịch sử.
  - Tab Gói ở Settings hiện ngày đăng ký và ngày hết hạn.
  - Trang Operator ghi rõ yêu cầu nào là gia hạn.

## Giới hạn

- Không có gì tự xác nhận tiền đã về: Operator phải đối chiếu sao kê bằng tay.
- Chưa gửi email nhắc gia hạn trước khi hết hạn.
- Số seat của Teams chỉ dùng để tính tiền; hạn mức seat vẫn là trần chung `TEAMS_MAX_SEATS`.
- Bảng giá do Operator phát hành ở `/ops/pricing` nay lưu ở server (`billing/pricing.py`,
  bảng `platform_settings` dòng `pricing`) và chính là giá backend dùng để tính tiền nâng gói.
  Phiên bản đầu lấy từ `core/plans.py::PAID_PLAN_PRICES_VND` (có test kiểm tra khớp
  `pricingData.ts`). Chi tiết: `docs/design/pricing-server.md`.
- Chưa quét mã QR thật bằng ứng dụng ngân hàng. Unit test chỉ kiểm tra cấu trúc chuỗi và CRC.
