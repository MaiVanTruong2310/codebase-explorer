# Kế hoạch: xác thực 2 lớp bằng ứng dụng Authenticator (TOTP)

Ngày lập: 2026-11-30. Đã chốt: tự làm (hướng A), dùng `cryptography` + `segno`, MFA tùy chọn
cho mọi gói. Bắt buộc theo workspace **chỉ cho Enterprise** (cập nhật 2026-12-01: Teams là nhóm
hợp tác giữa các tài khoản cá nhân nên không ép MFA, xem `enterprise-plan.md`).

## Trạng thái triển khai

Đã làm giai đoạn 1–3 (pytest với DB, ruff, mypy, typecheck đều pass ngày 2026-11-30):

- Backend: `auth/mfa.py`, migration `0015_user_mfa`, `api/routers/mfa.py`, bước MFA trong
  `POST /api/auth/login` và callback GitHub/Google, audit `account.mfa_*`, email báo bật/tắt và
  dùng mã khôi phục, lệnh `python -m explorer.cli mfa-key`.
- Test: `tests/unit/test_mfa.py` (vector RFC 6238), `tests/integration/test_mfa_api.py`.
- Frontend: `features/auth/MfaSettingsCard.tsx` (tab Bảo mật, phiên thật), bước nhập mã thật ở
  `LoginPage.tsx`, nhãn audit, trang pháp lý.

Khác so với kế hoạch bên dưới:

- Thiếu `MFA_ENCRYPTION_KEY`: app vẫn khởi động. Máy dev (`dev_auth_fallback` bật) dùng khoá dev
  cố định; bản triển khai báo `available: false` và bật MFA trả 503 `mfa_unavailable`.
- Sau GitHub/Google, backend chuyển về `/login?mfa=<provider>` (không phải `?step=mfa`).
- Ảnh QR trả trong trường `qr_svg` dạng `data:image/svg+xml`, giao diện hiện bằng `<img>`.

Giới hạn đã biết:

- Đăng nhập GitHub/Google kèm lời mời: tài khoản được thêm vào workspace trước bước nhập mã
  (`login_with_identity` chạy trước). Người chưa qua bước 2 vẫn chưa có phiên.
- Bộ đếm nhập sai (`LoginLimiter`) nằm trong bộ nhớ một tiến trình, như đăng nhập mật khẩu.
- `key_version` đã lưu nhưng chưa có lệnh mã hoá lại khi xoay khoá; đổi khoá lúc này làm mọi
  tài khoản đã bật MFA chỉ còn đăng nhập được bằng mã khôi phục.
- `sessions.mfa_verified_at` đã ghi nhưng chưa dùng (dành cho giai đoạn 4).
- Tài khoản demo trên trình duyệt vẫn dùng MFA mô phỏng trong `ProfilePage.tsx`.

Còn lại: giai đoạn 4 (bắt buộc MFA theo workspace, số liệu MFA thật cho trang thành viên và
Ops, Operator đặt lại MFA).

Mục tiêu: người dùng quét mã QR bằng Microsoft Authenticator, Google Authenticator (hoặc 1Password,
Authy...) rồi nhập mã 6 số mỗi lần đăng nhập. Cả hai ứng dụng đều dùng chuẩn TOTP (RFC 6238), nên
chỉ cần làm một cơ chế chung, không phải tích hợp riêng từng hãng.

## 0. Hiện trạng và việc cần chốt trước

- `backend/src/explorer/auth/mfa.py` là file rỗng. Backend chưa có MFA.
- Frontend đã có giao diện giả: `LoginPage.tsx` có bước MFA với `MOCK_MFA_CODE`, `authStore.ts`
  có `mfaEnabled`, `toggleMfa`, `recoveryCodes` chạy trên trình duyệt. Console hiện nhắc "Bật MFA
  ngay", trang thành viên và Ops hiện tỉ lệ MFA từ dữ liệu giả.
- `LegalPage.tsx` ghi rõ MFA chưa có trong bản Beta. `pricingData.ts` hứa: Starter "Tùy chọn MFA",
  Pro "MFA", Teams "MFA bắt buộc", Enterprise "MFA + SSO".
- `docs/design/open-questions.md` còn câu hỏi "MFA bắt buộc hay tùy chọn".

**Cần chốt 1 — tự làm hay dùng Appwrite.** Quyết định hosting ngày 2026-11-27 định chuyển toàn bộ
đăng nhập sang Appwrite Auth, và Appwrite có sẵn MFA TOTP kèm mã khôi phục. Nhưng trong `src/`
chưa có dòng nào dùng Appwrite; đăng nhập đang chạy là phiên cookie tự viết.

| Hướng | Ưu | Nhược |
|---|---|---|
| A. Tự làm trên phiên cookie hiện tại (kế hoạch bên dưới) | Dùng được ngay, không chờ di chuyển auth; kiểm soát audit, email, chính sách theo workspace | Nếu sau này chuyển sang Appwrite thì phần MFA phải bỏ hoặc di chuyển secret |
| B. Làm MFA của Appwrite khi chuyển auth | Không phải tự giữ secret TOTP | Phải chuyển xong toàn bộ đăng nhập trước; chính sách "bắt buộc theo workspace" vẫn phải tự làm ở backend |

Đề xuất: **A**, nếu việc chuyển sang Appwrite chưa có lịch cụ thể. Phần còn lại của tài liệu
viết cho hướng A; mục 8 ghi phần nào dùng lại được nếu sau này chuyển sang B.

**Cần chốt 2 — thư viện** (theo CLAUDE.md phải hỏi trước):

- Sinh và kiểm mã TOTP: tự viết bằng `hmac` + `hashlib` của thư viện chuẩn (khoảng 30 dòng, có
  vector test chính thức của RFC 6238). Không cần `pyotp`.
- Mã hoá secret TOTP trong DB: cần AES-GCM từ `cryptography`. Gói này đã có trong `.venv`
  (50.0.2, kéo theo gián tiếp) nhưng chưa khai báo trong `pyproject.toml`/`requirements*.txt`.
  Đề xuất khai báo trực tiếp.
- Vẽ mã QR: chọn một trong hai
  - backend sinh SVG bằng `segno` (Python thuần, không phụ thuộc), hoặc
  - frontend vẽ bằng gói npm `qrcode`.
  Đề xuất `segno`: secret không phải qua thêm thư viện JS, và trả SVG dùng thẳng được.

**Cần chốt 3 — chính sách.** Đề xuất: tùy chọn cho mọi gói; Enterprise có công tắc "bắt buộc
MFA" cho workspace (làm ở giai đoạn 4; Teams không có, đã chốt 2026-12-01). Câu trả lời này đóng câu hỏi trong `open-questions.md`.

## 1. Thông số TOTP (để tương thích Microsoft/Google Authenticator)

- SHA-1, 6 chữ số, chu kỳ 30 giây. Google Authenticator bỏ qua tham số `algorithm`/`digits` ở một
  số phiên bản, nên không dùng SHA-256 hay 8 chữ số.
- Secret 20 byte ngẫu nhiên (`secrets.token_bytes`), mã hoá Base32 không có `=`.
- URI: `otpauth://totp/Codebase%20Explorer:<email>?secret=...&issuer=Codebase%20Explorer`.
- Chấp nhận lệch đồng hồ ±1 bước (tức 90 giây). Lưu `last_used_step`; mã có bước nhỏ hơn hoặc
  bằng bước đã dùng bị từ chối (chống dùng lại mã vừa bị nhìn trộm).
- So sánh mã bằng `hmac.compare_digest`. Không ghi mã, secret hay URI vào log hoặc audit.

## 2. Dữ liệu (migration `0015_user_mfa`)

Bảng mới, cấp tài khoản (không có `tenant_id`, vì MFA thuộc người chứ không thuộc workspace):

- `user_mfa`
  - `user_id` (PK, FK `users`, CASCADE)
  - `secret_ciphertext` (bytea), `secret_nonce` (bytea), `key_version` (smallint)
  - `enabled_at` (NULL nghĩa là đang thiết lập, chưa xác nhận mã đầu tiên)
  - `setup_expires_at` (bản nháp hết hạn sau 10 phút)
  - `last_used_step` (bigint)
  - `created_at`, `updated_at`
- `mfa_recovery_codes`
  - `id`, `user_id` (FK, CASCADE), `code_hash` (bytea, SHA-256 như `auth/tokens.py`), `used_at`
  - 10 mã, mỗi mã 10 ký tự Base32 (khoảng 50 bit), hiện một lần duy nhất.
- `mfa_challenges`: bước đăng nhập giữa chừng (đã qua mật khẩu hoặc OAuth, chưa qua mã)
  - `id`, `token_hash` (unique), `user_id`, `remember`, `tenant_id` (workspace sẽ mở),
    `method` (`password` | `github` | `google`), `attempts`, `expires_at` (5 phút), `consumed_at`
- `sessions`: thêm cột `mfa_verified_at` (để biết phiên đã qua bước 2 lúc nào; dùng cho các thao
  tác nhạy cảm ở giai đoạn 3).

Khoá mã hoá: biến môi trường `MFA_ENCRYPTION_KEY` (32 byte, base64), khai báo `SecretStr` trong
`core/config.py`. AES-GCM với AAD là `user_id` (chép ciphertext sang user khác thì giải mã lỗi).
`key_version` để xoay khoá; sau này thay bằng envelope/KMS trong `crypto/` mà không đổi schema.
Thiếu khoá khi `dev_auth_fallback=False` thì app không khởi động; khi chạy cục bộ thì tắt tính năng
MFA và ghi cảnh báo.

## 3. Backend

### `auth/mfa.py` (logic thuần, không biết HTTP)

- `generate_secret()`, `provisioning_uri(email, secret)`, `totp_at(secret, step)`
- `verify_code(secret, code, *, now, last_step) -> int | None` (trả bước khớp)
- `start_setup(db, user)`, `confirm_setup(db, user, code) -> list[str]` (trả mã khôi phục)
- `disable(db, user)`, `regenerate_recovery_codes(db, user)`, `use_recovery_code(db, user, code)`
- `create_challenge(...)`, `resolve_challenge(db, raw)`, `complete_challenge(...)`

### API

Tài khoản (`api/routers/me.py`), cần phiên đăng nhập:

| Endpoint | Việc |
|---|---|
| `GET /api/me/mfa` | `{enabled, enabled_at, recovery_codes_left}` |
| `POST /api/me/mfa/setup` | Nhập lại mật khẩu (tài khoản chỉ có OAuth: phiên đăng nhập trong 10 phút gần đây). Trả `{secret, otpauth_uri, qr_svg}` |
| `POST /api/me/mfa/enable` | `{code}`. Bật MFA, trả 10 mã khôi phục, thu hồi các phiên khác |
| `POST /api/me/mfa/disable` | `{code}` hoặc `{recovery_code}`, kèm mật khẩu nếu có |
| `POST /api/me/mfa/recovery-codes` | `{code}`. Sinh bộ mã mới, huỷ bộ cũ |

`MeOut` thêm `mfa_enabled`; `api/types.ts` sửa theo `schemas.py`.

Đăng nhập (`api/routers/auth.py`):

1. `POST /api/auth/login`: đúng mật khẩu và user có MFA thì **không** tạo phiên. Tạo challenge,
   đặt cookie `cbx_mfa` (HttpOnly, SameSite=Lax, path `/api/auth/mfa`, 5 phút), trả
   `200 {mfa_required: true}`.
2. `POST /api/auth/mfa/verify`: `{code}` hoặc `{recovery_code}`. Đúng thì tạo phiên như cũ (phiên
   mới, chống session fixation), đánh dấu challenge đã dùng, xoá cookie `cbx_mfa`.
3. OAuth GitHub/Google (`_oauth_result`): user có MFA thì tạo challenge và chuyển về
   `/login?step=mfa` thay vì `/welcome`. Chế độ `link` không đổi (đã có phiên).
4. Đăng ký và nhận lời mời tạo tài khoản mới nên chưa có MFA, không đổi.

Chống dò mã:

- Mỗi challenge tối đa 5 lần sai, sau đó huỷ, phải đăng nhập lại từ đầu.
- Thêm khoá `mfa:<user_id>` vào `LoginLimiter` để giới hạn theo tài khoản qua nhiều challenge.
- Sai mật khẩu và sai mã trả thông báo khác nhau là chấp nhận được, vì đến bước mã thì kẻ tấn
  công đã biết mật khẩu đúng; nhưng `mfa_required` chỉ trả sau khi mật khẩu đúng.

Các luồng liên quan:

- Đặt lại mật khẩu qua email **không** tắt MFA. Sau khi đặt lại vẫn phải nhập mã.
- Mất điện thoại: dùng mã khôi phục. Mất cả mã khôi phục: Operator đặt lại MFA qua `/api/ops`
  (giai đoạn 4), ghi audit và gửi email; quy trình xác minh danh tính viết vào runbook.
- Tài khoản test (`dev_auth_fallback`) không có MFA.

Audit (`auth/audit.py::AuditAction`): `mfa_enabled`, `mfa_disabled`, `mfa_recovery_used`,
`mfa_recovery_regenerated`, `mfa_challenge_failed` (chỉ khi challenge bị huỷ vì quá số lần),
`mfa_reset_by_operator`. Không cần migration vì DB không ràng buộc `action`.

Email (`auth/notify.py`, `mail/templates.py`): báo khi bật, tắt, dùng mã khôi phục, khi
Operator đặt lại.

## 4. Frontend

- Cài đặt → tab Bảo mật: trình hướng dẫn 3 bước (quét QR hoặc nhập khoá thủ công → nhập mã xác
  nhận → hiện mã khôi phục, có nút sao chép và tải `.txt`, phải tích "Đã lưu" mới đóng). Nút tắt
  MFA và sinh lại mã khôi phục.
- `LoginPage.tsx`: bước MFA gọi `POST /api/auth/mfa/verify`, có liên kết "Dùng mã khôi phục"; xử
  lý `?step=mfa` sau OAuth. Bỏ `MOCK_MFA_CODE` và phần MFA giả trong `authStore.ts`.
- `ConsoleHomePage` lấy `mfaEnabled` từ `/api/me`. Trang thành viên và Ops chỉ hiện trạng thái MFA
  khi API trả số thật (giai đoạn 4); trước đó ẩn hoặc ghi "Sắp có" (theo nguyên tắc landing trung
  thực).
- Khi giai đoạn 2 xong: sửa `LegalPage.tsx` và changelog, bỏ câu "MFA chưa có trong bản Beta".

## 5. Kiểm thử

- Unit: vector test của RFC 6238 phụ lục B (bản SHA-1); lệch ±1 bước được chấp nhận, ±2 bị từ
  chối; chống dùng lại cùng bước; Base32 và URI; mã hoá/giải mã AES-GCM, sai AAD thì lỗi; mã khôi
  phục chỉ dùng được một lần.
- Integration (cần `TEST_DATABASE_URL`): bật MFA → đăng nhập mật khẩu trả `mfa_required`, không có
  cookie phiên; verify đúng thì có phiên; sai 5 lần thì challenge bị huỷ; challenge hết hạn; OAuth
  callback chuyển về `/login?step=mfa`; đặt lại mật khẩu không tắt MFA; bật MFA thu hồi phiên khác;
  bản nháp thiết lập hết hạn; audit được ghi.
- Thủ công: quét QR bằng Microsoft Authenticator và Google Authenticator thật trên điện thoại.
- `ruff`, `mypy`, `npm run typecheck`.

## 6. Thứ tự triển khai (mỗi giai đoạn một PR)

1. `feature/mfa-core`: `auth/mfa.py`, migration 0015, cấu hình khoá, endpoint `/api/me/mfa/*`,
   test unit và integration. Chưa ảnh hưởng đăng nhập.
2. `feature/mfa-login`: challenge cho đăng nhập mật khẩu và OAuth, giới hạn số lần, audit, email.
3. `feature/mfa-ui`: trình hướng dẫn trong Cài đặt, bước MFA thật ở trang đăng nhập, bỏ mã giả,
   sửa Legal/changelog.
4. `feature/mfa-policy`: công tắc "bắt buộc MFA" chỉ cho Enterprise (khớp `core/plans.py` và
   `pricingData.ts`; thành viên chưa bật bị chuyển đến trang thiết lập, các API khác trả 403
   `mfa_setup_required`), số liệu MFA thật cho trang thành viên và Ops, Operator đặt lại MFA.
   Có thể thêm yêu cầu nhập lại mã cho thao tác nhạy cảm (xoá workspace, chuyển owner) dựa trên
   `sessions.mfa_verified_at`.

## 7. Cập nhật tài liệu

- `docs/security/threat-model.md`: thêm mối đe doạ lộ mật khẩu, dò mã, dùng lại mã, lộ DB (secret
  đã mã hoá), mất khoá `MFA_ENCRYPTION_KEY` (mọi người phải dùng mã khôi phục).
- `docs/security/key-revocation-runbook.md`: xoay `MFA_ENCRYPTION_KEY` bằng `key_version`.
- `docs/design/auth-and-access.md`, `open-questions.md`, `docs/deploy/` (biến môi trường mới).

## 8. Nếu sau này chuyển sang Appwrite Auth

Dùng lại được: giao diện, chính sách bắt buộc theo workspace, audit, email. Phải bỏ: bảng
`user_mfa`, `mfa_challenges`, secret đã mã hoá (Appwrite giữ secret, người dùng phải quét QR lại vì
không chuyển secret sang Appwrite được). Nên quyết định hướng A/B trước khi làm giai đoạn 1.
