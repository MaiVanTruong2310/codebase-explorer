# Xác thực và phân quyền truy cập repo

Trạng thái: **cách A đã có code** (nhánh `feature/auth-backend`), cách C mới là thiết kế.
Cập nhật: 2026-11-27. Mục 6 ghi chỗ code khác thiết kế và việc còn lại của cách A.

Tài liệu ghi lại cách người dùng đăng nhập và cách quyết định ai được xem repo nào. Có hai giai đoạn:

- **Cách A (làm trước):** hệ thống tự quản thành viên và quyền repo. Đăng nhập bằng mật khẩu hoặc GitHub.
- **Cách C (làm sau, cùng lúc với GitHub App):** với repo lấy từ GitHub, quyền xem có thể đi theo quyền
  trên GitHub. Schema của cách A đã chừa sẵn chỗ cho cách C.

Các quyết định đã chốt:

1. Nhiều người dùng thuộc một công ty (tenant); mỗi user thuộc đúng một tenant (`users.tenant_id`).
2. Thành viên vào công ty bằng **link mời do admin tạo và tự gửi**. Chưa có dịch vụ email.
3. Web dùng **phiên lưu phía server** với cookie, không dùng JWT.
4. Đăng nhập GitHub dùng chung **GitHub App** với phần đồng bộ repo, không tạo OAuth App riêng.

---

## 1. Khái niệm

| Khái niệm | Ý nghĩa |
|---|---|
| Xác thực (authentication) | Người này là ai. Mật khẩu hoặc GitHub chỉ trả lời câu này |
| Thành viên công ty | User thuộc tenant nào. Chỉ có qua đăng ký công ty mới hoặc qua lời mời |
| Vai trò (`users.role`) | `admin` quản lý thành viên, repo, khoá; `developer` chỉ xem |
| Quyền repo | User thấy được repo nào trong tenant của mình, quyết định bởi `repos.access_mode` |

Đăng nhập bằng GitHub **không** cho quyền vào công ty hay vào repo. Nó chỉ chứng minh danh tính, giống
đăng nhập bằng Google.

---

## 2. Cách A: hệ thống tự quản

### 2.1 Bảng

```
users (sửa)
  email           unique trên lower(email)
  role            CHECK IN ('admin','developer')
  password_hash   NULL khi chỉ đăng nhập bằng GitHub
  + last_login_at, updated_at

sessions
  id uuid PK, tenant_id, user_id → users ON DELETE CASCADE
  token_hash bytea UNIQUE          -- cookie chứa token gốc, DB chỉ lưu hash
  created_at, last_seen_at, expires_at, revoked_at NULL
  user_agent text NULL             -- hiển thị ở trang "phiên thiết bị"

invites
  PK (tenant_id, id uuid)
  email citext, role CHECK IN ('admin','developer')
  token_hash bytea UNIQUE, invited_by → users
  created_at, expires_at (mặc định 7 ngày), accepted_at NULL, revoked_at NULL
  UNIQUE (tenant_id, lower(email)) WHERE accepted_at IS NULL AND revoked_at IS NULL

user_identities
  PK (provider, provider_user_id)  -- 'github' + id số của GitHub (không đổi)
  user_id → users ON DELETE CASCADE, tenant_id
  login text, created_at, last_login_at
  UNIQUE (user_id, provider)

repos (thêm)
  access_mode varchar(16) CHECK IN ('tenant','manual','github')  DEFAULT 'tenant'

repo_access
  PK (tenant_id, repo_id, user_id)
  role CHECK IN ('viewer','maintainer')
  source varchar(16) CHECK IN ('manual','github')   -- 'github' dành cho cách C
  granted_by → users NULL, created_at, synced_at NULL
```

Ý nghĩa của `access_mode`:

| Giá trị | Ai thấy repo | Có trong cách A |
|---|---|---|
| `tenant` | Mọi thành viên của tenant | Có (mặc định) |
| `manual` | Admin, và user có dòng `repo_access` | Có |
| `github` | Admin, và user có quyền đọc repo trên GitHub (xem mục 3) | Không, cách C |

Admin luôn thấy mọi repo của tenant mình.

### 2.2 Phiên đăng nhập

- Cookie `cbx_session`: HttpOnly, SameSite=Lax, `Secure` khi chạy HTTPS. Giá trị là 32 byte ngẫu nhiên.
- Hết hạn sau 30 ngày (trượt theo `last_seen_at`, cập nhật tối đa một lần mỗi giờ để không ghi DB liên tục).
- Đăng xuất, đổi mật khẩu, admin vô hiệu hoá user: thu hồi phiên (`revoked_at`).
- Sau mỗi lần đăng nhập luôn tạo phiên mới (chống session fixation).
- Chống CSRF: request thay đổi dữ liệu (POST, PUT, PATCH, DELETE) phải có header `Origin` thuộc danh
  sách cho phép.
- Giới hạn đăng nhập sai theo email và theo IP.

### 2.3 Đăng ký và mật khẩu

- `POST /api/auth/register`: tạo tenant mới và user `admin` đầu tiên.
- Mật khẩu băm bằng argon2id (`argon2-cffi`, đã có trong dependency).
- Thông báo lỗi đăng nhập không cho biết email có tồn tại hay không.
- Quên mật khẩu và xác minh email cần dịch vụ gửi email, để sau.

### 2.4 Link mời

1. Admin gọi `POST /api/admin/invites` (email, role). API trả link `/invite/<token>` **một lần duy nhất**;
   giao diện có nút sao chép để admin tự gửi.
2. `GET /api/invites/<token>` trả tên công ty, email và role, không trả token.
3. Người được mời chọn đặt mật khẩu hoặc tiếp tục bằng GitHub. Hệ thống tạo user trong tenant của lời
   mời, đặt `accepted_at`, tạo phiên.
4. Admin xem lời mời đang chờ, thu hồi, hoặc tạo lại link (token cũ hết hiệu lực).

Lời mời gắn với email. Khi chấp nhận bằng GitHub, email **đã xác minh** trên GitHub phải trùng email
của lời mời, nên link bị lộ cũng không dùng được.

### 2.5 Đăng nhập bằng GitHub

Cấu hình: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URL`. Secret chỉ nằm trong
`.env` (local) hoặc Secrets Manager; không ghi vào code, log, hay tài liệu. Gọi GitHub bằng `httpx`.

```
Trình duyệt                    Backend                                 GitHub
 │ Bấm "Đăng nhập GitHub"
 ├──GET /api/auth/github/start?invite=<token?>&mode=login|link──►
 │          tạo state + PKCE verifier, lưu vào cookie ngắn hạn (10 phút, dùng một lần)
 │◄── 302 github.com/login/oauth/authorize?client_id&redirect_uri&state&code_challenge ──
 ├───────────────────────────────────────────────────────────────────────────►│ đồng ý
 │◄──────────────── 302 /api/auth/github/callback?code&state ─────────────────────┤
 ├──callback──►  1. so state với cookie
 │              2. POST /login/oauth/access_token (code, code_verifier, secret)
 │              3. GET /user, GET /user/emails (chỉ lấy email verified)
 │              4. ánh xạ sang user (bảng dưới)
 │              5. tạo phiên, đặt cookie; cách A không lưu token GitHub
 │◄── 302 về đường dẫn tương đối trong ứng dụng ──
```

Ánh xạ ở bước 4:

| Trường hợp | Xử lý |
|---|---|
| Đã có `user_identities` | Đăng nhập |
| Chưa có, đi qua link mời | Email verified trùng email lời mời: tạo user trong tenant đó và liên kết. Không trùng: từ chối |
| Chưa có, không qua lời mời | Đăng ký công ty mới, người này là admin |
| Email trùng một tài khoản mật khẩu đã có | **Không tự liên kết.** Yêu cầu đăng nhập bằng mật khẩu rồi liên kết trong Hồ sơ |
| `mode=link` (đã đăng nhập) | Gắn identity vào user hiện tại, nếu identity chưa thuộc user khác |

Gỡ liên kết GitHub hoặc Google chỉ được phép khi user còn cách đăng nhập khác (mật khẩu hoặc
danh tính kia).

Chạy local: callback `http://localhost:5173/api/auth/github/callback`. Vite proxy `/api` sang cổng 8000
nên cookie và callback cùng origin.

### 2.5b Đăng nhập bằng Google

Cùng luồng và cùng bảng ánh xạ với GitHub (code dùng chung trong `auth/identity_login.py`), khác ở:

- Cấu hình: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URL` (mặc định
  `{APP_BASE_URL}/api/auth/google/callback`). Tạo OAuth client loại "Web application" trên Google
  Cloud và khai báo đúng redirect URI đó; khi màn hình đồng ý còn ở chế độ Testing phải thêm email
  người thử vào test users.
- Authorization Code + PKCE với scope `openid email profile`, rồi đọc endpoint `userinfo` của OpenID
  Connect. Khoá danh tính là `sub` (không đổi); `login` lưu email để hiển thị.
- Chỉ nhận email khi Google trả `email_verified = true`; không có thì báo
  `google_no_verified_email`, không tạo tài khoản.
- Đăng ký qua Google (không có lời mời) đặt tên công ty theo tên hiển thị của tài khoản Google.

Giao diện hỏi `GET /api/auth/providers` để chỉ bật nút của nhà cung cấp đã cấu hình. Đăng nhập OAuth
xong, backend chuyển về `/app?login=<provider>` để giao diện nạp hồ sơ từ `/api/me`.

### 2.6 Thay `dev_context`

- Dependency mới đọc cookie, tìm phiên còn hạn, trả `TenantContext` (tenant, user, role).
- `tenancy.open_repo` kiểm tra thêm quyền repo theo `access_mode`. Không có quyền thì trả 404, giống repo
  không tồn tại.
- `require_admin` cho các API quản trị.
- `dev_context` chỉ còn dùng trong test và CLI.

### 2.7 API (cách A)

| Method | Đường dẫn | Quyền |
|---|---|---|
| POST | `/api/auth/register` | Công khai |
| POST | `/api/auth/login`, `/api/auth/logout` | Công khai / đã đăng nhập |
| GET | `/api/auth/github/start`, `/api/auth/github/callback` | Công khai |
| GET | `/api/auth/google/start`, `/api/auth/google/callback` | Công khai |
| GET | `/api/auth/providers` (cách đăng nhập đang bật) | Công khai |
| GET | `/api/me` | Đã đăng nhập |
| GET, DELETE | `/api/me/sessions[/{id}]` | Đã đăng nhập |
| DELETE | `/api/me/identities/{github,google}` | Đã đăng nhập |
| GET, PUT | `/api/tenant/plan` (PUT: đổi gói) | Đã đăng nhập / Admin |
| GET, POST, DELETE | `/api/admin/invites[/{id}]` | Admin |
| GET | `/api/invites/{token}`, POST `/api/invites/{token}/accept` | Công khai |
| GET, PATCH | `/api/admin/users[/{id}]` (đổi role, vô hiệu hoá) | Admin |
| PATCH | `/api/admin/repos/{id}` (`access_mode`) | Admin |
| GET, PUT, DELETE | `/api/admin/repos/{id}/access[/{user_id}]` | Admin |

`/api/me` trả các trường mà `frontend/src/features/auth/authStore.ts` đang dùng: `role`, `tenantId`,
`tenantName`, `tenantSlug`.

---

## 3. Cách C: quyền repo theo GitHub (làm sau)

### 3.1 Vì sao cần

Web có tính năng xem code (`GET /code`). Khi repo được đồng bộ từ GitHub, một người bị chặn xem repo trên
GitHub nhưng vẫn mở được code trên web là **lộ code**. Cách A cũng không tự gỡ quyền khi nhân viên nghỉ
việc và bị xoá khỏi tổ chức GitHub.

### 3.2 Quy tắc

Với repo có `access_mode = 'github'`, user thấy repo khi **cả ba** điều sau đúng:

1. Là thành viên của tenant (qua lời mời, như cách A).
2. Đã liên kết GitHub (`user_identities`).
3. Có quyền đọc repo đó trên GitHub, theo kết quả đồng bộ gần nhất còn hạn.

Admin không cấp tay được cho repo ở chế độ này (dòng `repo_access` có `source = 'manual'` bị bỏ qua).
Muốn cấp tay thì đổi repo sang `manual`. Như vậy quyền trên web không bao giờ rộng hơn quyền trên GitHub.

**Từ chối khi không kiểm tra được (fail-closed):** quyền đồng bộ quá thời hạn (đề xuất 24 giờ) mà không
làm mới được thì coi là không có quyền, và giao diện báo lý do.

Tuỳ chọn ở cấp tenant: **chỉ cho đăng nhập nếu là thành viên tổ chức GitHub X** (lưu `github_org_id`).

### 3.3 Lưu quyền

Dùng lại `repo_access` với `source = 'github'`, có `synced_at`. Khi đồng bộ, hệ thống chỉ thêm, sửa, xoá
các dòng `source = 'github'`; không đụng dòng cấp tay.

Bảng cần thêm khi làm cách C:

```
tenants (thêm)
  github_org_id bigint NULL, require_github_org bool DEFAULT false,
  deactivate_on_org_removal bool DEFAULT false

github_installations
  PK (tenant_id, installation_id bigint)
  account_login, account_id, created_at, suspended_at NULL

repos (thêm)
  github_installation_id bigint NULL, github_repo_id bigint NULL

user_identities (thêm, nếu chọn đồng bộ bằng token của user)
  access_token_ciphertext bytea NULL, refresh_token_ciphertext bytea NULL,
  token_expires_at, refresh_expires_at
```

Token GitHub, nếu lưu, phải mã hoá (cùng cơ chế mã hoá phong bì với tên biến) và không bao giờ trả ra API.

### 3.4 Nguồn dữ liệu quyền

Có hai cách, có thể dùng cả hai:

| Cách | Gọi API | Ưu | Nhược |
|---|---|---|---|
| Token của user | `GET /user/installations/{id}/repositories` (liệt kê repo user có quyền trong một lần cài App) | Đúng quyền của chính user, gồm quyền qua team | Token user hết hạn sau 8 giờ, refresh token sau 6 tháng; phải lưu token đã mã hoá |
| Token của installation | Liệt kê collaborator của repo, hoặc hỏi quyền của từng user | Không cần lưu token user; đồng bộ chạy nền được | Cần cấp thêm quyền cho App; tốn lượt gọi API khi repo có nhiều người |

Quyền GitHub App cụ thể cho từng endpoint **cần kiểm chứng trên tài liệu GitHub** trước khi làm; chưa
xác minh trong tài liệu này.

### 3.5 Khi nào đồng bộ

1. **Lúc đăng nhập GitHub:** làm mới quyền của user đó.
2. **Webhook:** nhận và cập nhật ngay. Các sự kiện liên quan: `member` (collaborator của repo),
   `membership` và `team` (thành viên team, team được thêm hoặc gỡ khỏi repo), `organization`
   (`member_removed`), `repository` (đổi private hoặc public, chuyển, xoá), `installation` và
   `installation_repositories`, `github_app_authorization` (user thu hồi quyền của App). Danh sách sự
   kiện cũng cần kiểm chứng lại khi làm.
3. **Đối soát định kỳ** (đề xuất 6 giờ): job nền đồng bộ lại toàn bộ, phòng khi mất webhook.

Webhook phải xác thực chữ ký HMAC-SHA256 (`GITHUB_WEBHOOK_SECRET_ID`) và xử lý qua hàng đợi, không xử lý
trực tiếp trong request.

### 3.6 Nghỉ việc (offboarding)

- `organization.member_removed` → xoá mọi `repo_access` có `source = 'github'` của user đó trong tenant.
- Nếu tenant bật `deactivate_on_org_removal`: vô hiệu hoá user và thu hồi mọi phiên.
- Ghi `audit_log` cho mỗi lần thay đổi quyền do đồng bộ.

---

## 4. Thứ tự triển khai

| Bước | Nội dung | Ghi chú |
|---|---|---|
| A1 | Migration `0005_auth`: sửa `users`; thêm `sessions`, `invites`, `user_identities`, `repo_access`, `repos.access_mode` | Làm ngay |
| A2 | Mật khẩu, phiên, đăng ký, đăng nhập, `/me`, thay `dev_context`, `require_admin` | |
| A3 | Lời mời | |
| A4 | Đăng nhập và liên kết GitHub | Cần tạo GitHub App và điền `.env` |
| A5 | Quyền repo theo `tenant` và `manual` trong `open_repo` | Test tenant_isolation cho cả quyền repo |
| C1 | GitHub App: cài App, `github_installations`, đồng bộ repo | Thuộc phần GitHub |
| C2 | `access_mode = 'github'`, đồng bộ quyền lúc đăng nhập | |
| C3 | Webhook quyền, đối soát định kỳ, offboarding | Cần hàng đợi job |
| C4 | Giới hạn đăng nhập theo tổ chức GitHub | |

Test GitHub dùng `httpx.MockTransport`, không gọi GitHub thật.

## 5. Câu hỏi mở

1. Thời hạn phiên (30 ngày) và thời hạn lời mời (7 ngày) có phù hợp không.
2. Cách C: đồng bộ bằng token user, token installation, hay cả hai.
3. Thời hạn quyền đồng bộ trước khi từ chối (đề xuất 24 giờ).
4. Có cho user không liên kết GitHub xem repo chế độ `github` hay không (đề xuất: không).
5. Khi xoá khỏi tổ chức GitHub: chỉ gỡ quyền repo, hay vô hiệu hoá luôn tài khoản (đang để tenant chọn).

## 6. Trạng thái triển khai cách A

Code: `backend/src/explorer/auth/` (mật khẩu, token, phiên, lời mời, GitHub, Google, phân quyền
repo), `api/routers/auth.py`, `me.py`, `admin_users.py`, `repos.py`, `api/deps.py`, migration
`0006_auth` (nối sau `0005_tenant_plan`). Test: `tests/unit/test_auth_units.py`,
`tests/integration/test_auth_api.py`, `tests/tenant_isolation/test_auth_isolation.py`.

Giao diện: trang Đăng nhập và Đăng ký gọi API thật (`frontend/src/features/auth/remoteAuth.ts`);
hồ sơ trả về được chép vào `authStore` với `session.source = "api"`. Các phần khác của console
(thành viên, token, phiên thiết bị, MFA) vẫn chạy dữ liệu giả trên trình duyệt.

Khác hoặc thêm so với mục 2:

- **`DEV_AUTH_FALLBACK`** (mặc định bật): request không có cookie chạy dưới tài khoản test, để
  giao diện chưa có màn đăng nhập vẫn dùng được khi chạy cục bộ. Cookie sai hoặc hết hạn vẫn trả
  401. **Phải tắt khi triển khai.** Backend ghi cảnh báo vào log lúc khởi động khi biến này bật.
- **Chỉ admin** được thêm repo, quét lại repo, đổi `access_mode` và cấp quyền repo. Trước đây ai
  cũng gọi được `POST /api/repos`, mà API đó đọc thư mục bất kỳ trên máy chủ.
- `access_mode = 'github'` chưa đặt được qua API (trả 422). Nếu DB có giá trị này, chỉ admin thấy
  repo.
- Lời mời và hồ sơ user có thêm `name` và `job_title`, khớp với giao diện.
- Đăng ký qua GitHub (không có lời mời) đặt tên công ty theo username GitHub; người dùng đổi
  tên công ty sau (API đổi tên chưa có).
- Chặn đăng nhập sai đếm **trong bộ nhớ của một tiến trình**. Chạy nhiều tiến trình hoặc nhiều
  máy thì phải chuyển bộ đếm sang DB hoặc Redis.
- `POST /api/auth/register` trả 409 khi email đã có tài khoản, nên lộ việc email đã đăng ký.
  Muốn tránh thì phải xác minh email trước, việc này cần dịch vụ gửi email.

Chưa làm trong cách A: quên mật khẩu, xác minh email, đặt mật khẩu cho tài khoản chỉ có
GitHub/Google, API đổi tên công ty, MCP token, và nối các trang console còn lại vào API.

Xác thực 2 lớp bằng ứng dụng Authenticator (TOTP) đã làm, tùy chọn cho mọi gói: xem
`docs/design/mfa-totp-plan.md`. Bắt buộc MFA theo workspace (Teams/Enterprise) chưa làm.
