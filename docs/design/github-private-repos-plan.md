# Repo GitHub private và danh sách repo tự hiện (tài khoản cá nhân)

Trạng thái: **đã làm phần C1** (cài App, gắn installation, quét repo private, tự gắn khi
đăng nhập GitHub, bước kết nối ngay sau đăng nhập). Phạm vi: tài khoản GitHub cá nhân.
Organization làm sau, cùng cơ chế nhưng cần admin org duyệt và quyền theo team (cách C trong
`auth-and-access.md`).

## Quyết định (30/11/2026)

- Dùng **GitHub App installation**, không xin OAuth scope `repo`. App chỉ xin `Contents: read`
  và `Metadata: read`; người dùng tự chọn repo; không lưu token nào (token installation sống
  1 giờ, chỉ giữ trong bộ nhớ tiến trình).
- **Gần như bắt buộc kết nối nguồn code**: workspace chưa kết nối thì trang Repo thay ô thêm
  repo bằng bước "Kết nối nguồn code" với hai lựa chọn: GitHub, hoặc tải thư mục lên (đang tắt,
  ghi "Sắp có"). Backend trả 409 `github_not_connected` khi thêm repo GitHub (kể cả công khai)
  lúc chưa kết nối. Repo đã có vẫn xem được. Chỉ chặn trang Repo; Hồ sơ, Bảo mật, Gói, Thành
  viên vẫn vào được.
- **Chặn cả khi máy chủ chưa cấu hình App** (01/12/2026): `Settings.github_connect_enforced` bật
  khi đã cấu hình App, và luôn bật khi không chạy cục bộ. Production thiếu `GITHUB_APP_*` thì bước
  kết nối báo lỗi cấu hình máy chủ, không quay về ô dán link. Chỉ máy dev (localhost) chưa cấu
  hình App mới thêm repo kiểu cũ.
- **Đã kết nối vẫn cho dán URL repo GitHub công khai** của người khác (ô dưới danh sách repo).
- **Ô đường dẫn thư mục chỉ khi chạy cục bộ**: `Settings.local_scan_allowed` =
  `local_scan_enabled` và localhost. Trên máy chủ, backend trả 403 và giao diện ẩn ô này.
- Áp dụng cho mọi cách đăng nhập (Google, mật khẩu, GitHub): đăng nhập bằng GitHub không có
  nghĩa là đã cho App đọc repo. Bước kết nối tự gắn danh tính GitHub nếu tài khoản chưa có.
- **Repo private mặc định `access_mode = manual`**: chỉ owner/admin thấy, admin cấp thêm cho
  thành viên ở "Thành viên & quyền repo".

## Nghiệp vụ sau đăng nhập (01/12/2026)

Mục tiêu: người dùng cá nhân đăng nhập xong là thấy repo của mình, không dán link.

| Tình huống | Kết quả |
|---|---|
| Owner/admin, workspace chưa kết nối (đăng nhập bằng mật khẩu, Google, hoặc GitHub chưa cài App) | `/api/me` trả `github_connect_required = true`; giao diện đưa thẳng tới `/console/repos`, nơi bước "Kết nối nguồn code" thay ô thêm repo |
| Đăng nhập bằng GitHub, App **đã cài** trên tài khoản đó, là owner/admin của workspace đang mở | Backend dùng luôn token đăng nhập gọi `GET /user/installations` và gắn installation (cùng quy tắc với bước kết nối), ghi nhật ký `github.connected` với `via = login`. Repo hiện ngay |
| Đăng nhập GitHub lần đầu (chưa có workspace) | Chưa gắn được (chưa có workspace). Sau khi tạo workspace ở `/welcome`, người dùng tới bước kết nối và bấm "Đã cài App rồi?" |
| Tài khoản bật xác thực 2 lớp | Không tự gắn lúc đăng nhập (chưa qua bước 2 thì chưa ghi gì); dùng bước kết nối |
| GitHub lỗi khi hỏi installation | Vẫn đăng nhập bình thường, chỉ chưa gắn App |
| Developer, read-only | Không bị yêu cầu; chưa có repo thì thấy lời nhắc nhờ admin |

Cài App lần đầu luôn cần chính chủ bấm trên GitHub (đó là bước cấp quyền đọc repo private);
từ lần sau đăng nhập bằng GitHub là đủ. Trang đích được chọn bởi `withGitHubConnectStep`
(`frontend/src/features/console/consolePaths.ts`) sau đăng nhập mật khẩu, xác thực 2 lớp, đăng
ký gói Starter và `/welcome`. Đăng ký gói trả phí vẫn tới trang thanh toán trước.

## Luồng kết nối

1. Owner/admin bấm "Kết nối GitHub" → `GET /api/auth/github/install?step=install`: đặt cookie
   state (gắn workspace đang chọn), chuyển tới `https://github.com/apps/<slug>/installations/new`.
   "Đã cài App rồi?" dùng `step=authorize`, bỏ qua trang cài.
2. GitHub quay về **Setup URL** `GET /api/auth/github/setup`, route này chuyển tiếp sang bước cấp
   quyền OAuth của App với cùng state. Không tin `installation_id` trên URL.
3. `GET /api/auth/github/callback` (chế độ `install`): đổi `code` lấy token của người dùng, đọc
   danh tính và `GET /user/installations`. Chỉ gắn installation có `account.type = User` và
   `account.id` trùng id GitHub của chính người đó. Token dùng xong bỏ.
4. Về `/console/repos?github=connected` hoặc `?github_error=<mã>`.

Mã lỗi: `github_state`, `github_denied`, `github_failed`, `github_forbidden` (không phải
owner/admin), `github_app_disabled`, `github_not_installed`, `github_pending` (cài vào org cần
duyệt), `github_linked_elsewhere` (GitHub đã gắn người khác), `already_linked` (tài khoản đã gắn
GitHub khác).

## Dữ liệu (migration `0018_github_installations`)

- `github_installations (tenant_id, installation_id)`: account_id, account_login, account_type,
  linked_by, created_at, suspended_at. Một installation có thể gắn vào nhiều workspace của
  cùng người.
- `repos.github_installation_id`, `repos.github_repo_id`: repo quét bằng token installation.
  Không có khoá ngoại tới bảng trên, vì gỡ App không được xoá đồ thị đã quét.

## Mã nguồn

| Phần | File |
|---|---|
| JWT App, token installation (cache), liệt kê repo, `/user/installations` | `github/app_auth.py` |
| Gắn, gỡ, tìm installation đọc được repo | `github/installations.py` |
| Kiểm chữ ký webhook | `github/webhook_verify.py` |
| Bước kết nối (install, setup, callback) | `api/routers/auth.py` |
| `GET /github/status`, `GET /github/repos`, `DELETE /github/installations/{id}`, `POST /github/webhook` | `api/routers/github.py` |
| Thêm repo qua App | `api/routers/repos.py::add_github_repo` |
| Tải tarball, đọc file, kiểm commit mới bằng token | `github/tarball.py`, `github/contents.py`, `worker/upstream.py` |
| Giao diện | `frontend/src/features/github/GitHubSource.tsx`, `pages/repos/ReposPage.tsx` |

Tarball private lấy qua `GET /repos/{o}/{r}/tarball/{sha}`; GitHub chuyển hướng sang codeload
với URL có chữ ký tạm, httpx bỏ header `Authorization` khi đổi host. File để xem code lấy qua
API contents (`application/vnd.github.raw`) vì raw.githubusercontent không nhận token installation.

Webhook xử lý `installation` deleted (gỡ khỏi mọi workspace, ghi nhật ký `github.disconnected`)
và suspend/unsuspend. Đang xử lý trực tiếp trong request vì chưa có hàng đợi job.
`/api/github/webhook` được miễn lớp HTTP Basic tạm thời (`api/access_gate.py`) vì có chữ ký riêng.

## Cấu hình GitHub App (người dùng tự làm trên GitHub)

Trên https://github.com/settings/apps (App đang dùng cho đăng nhập, hoặc App mới):

- **Callback URL**: `{APP_BASE_URL}/api/auth/github/callback` (đã có cho đăng nhập).
- **Setup URL**: `{APP_BASE_URL}/api/auth/github/setup`. Không bật "Request user authorization
  (OAuth) during installation" (luồng tự làm bước này), có thể bật "Redirect on update".
- **Webhook**: bật, URL `{API}/api/github/webhook`, đặt secret = `GITHUB_WEBHOOK_SECRET`.
  Sự kiện: chỉ cần mặc định (installation).
- **Permissions → Repository**: `Contents: Read-only`, `Metadata: Read-only`.
- **Where can this GitHub App be installed?**: "Any account" để người dùng khác cài được.
- Tạo **private key** (.pem) → `GITHUB_APP_PRIVATE_KEY`. Ghi `App ID` → `GITHUB_APP_ID`,
  phần cuối URL `https://github.com/apps/<slug>` → `GITHUB_APP_SLUG`.

`GITHUB_CLIENT_ID/SECRET` phải là của **cùng App** (client id GitHub App bắt đầu bằng `Iv`).
Nếu đăng nhập đang dùng OAuth App (client id bắt đầu bằng `Ov`) thì phải đổi sang GitHub App.

## Giới hạn hiện tại

- Chỉ tài khoản cá nhân; installation của organization bị bỏ qua khi gắn.
- Quét vẫn đồng bộ trong request; repo lớn có thể vượt timeout của proxy.
- Liệt kê tối đa 1.000 repo mỗi installation (`MAX_PAGES`), có cờ `truncated`.
- Chưa có webhook `push` để báo bản mới (vẫn hỏi GitHub khi mở repo, giữ 5 phút).
- Gỡ App: đồ thị cũ vẫn xem được, nhưng quét lại và xem code báo lỗi "không còn quyền".

## Để sau (ghi nhớ)

- **Upload dự án** (zip/tarball từ máy người dùng) cho người không dùng GitHub. Nút đã có trong
  bước "Kết nối nguồn code" nhưng đang tắt. Cần: giới hạn dung lượng theo gói, giải nén an toàn
  dùng lại `discover/safe_extract.py`, nơi lưu file tạm, và cách đọc lại code cho `GET /code`
  (hiện không lưu nội dung code trong DB).
- Ô "thư mục repo" trên bản triển khai công khai: đường dẫn trỏ vào đĩa của server, không có ý
  nghĩa với người dùng cuối. Nên đặt `LOCAL_SCAN_ENABLED=false` ở production.
- GitHub organization (cách C), GitLab, Bitbucket.
- Webhook `push` và hàng đợi job cho webhook.
