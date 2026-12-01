# Kế hoạch gói Enterprise và mô hình hai loại người dùng

Trạng thái: **thiết kế, chưa có code**. Cập nhật: 2026-12-01.
Liên quan: `auth-and-access.md`, `manual-billing-vietqr.md`, `mfa-totp-plan.md`, `login-ips.md`.

## 1. Hai mô hình, không phải hai mức

| | Cá nhân / Pro / Teams (hợp tác) | Enterprise (công ty quản lý) |
|---|---|---|
| Tài khoản thuộc về | Chính người dùng | Công ty |
| Cách vào dự án | Tự đăng ký, được mời, nhiều workspace | Chỉ do admin công ty tạo và cấp. Không tự đăng ký, không nhận lời mời |
| Kiểm soát giữa người với người | Không ai ép ai, rời workspace tự do | Admin có quyền cao nhất trên từng developer |
| Phạm vi tài khoản | Nhiều workspace | Đúng một công ty |
| Quyền xem repo | Theo thoả thuận trong nhóm | Admin quyết định từng developer, mặc định không thấy |

Ranh giới cứng: tài khoản là `personal` hoặc `managed`. Tài khoản `managed` không vào workspace nào ngoài
công ty của nó, kể cả xem hay thêm repo công khai. Tài khoản `personal` không vào workspace Enterprise.

## 2. Các quyết định đã chốt (2026-12-01)

1. **Teams theo kiểu Google Family.** Chỉ có hai vai trò: **chủ nhà** (owner) và **thành viên**. Chủ nhà trả
   tiền, mời và gỡ thành viên khỏi workspace, đổi gói. Không xem IP hay thiết bị, không khoá tài khoản, không
   ép MFA. Thành viên rời tự do. Audit ở Teams chỉ gồm hành động quản trị và hiện cho mọi thành viên.
2. **MFA bắt buộc chỉ ở Enterprise.** Teams giữ MFA tuỳ chọn vì là tài khoản cá nhân.
3. **Xem IP đăng nhập chỉ ở Enterprise** (`login_ips.COMPANY_PLANS` chỉ còn `enterprise`).
4. **Cấp tài khoản bằng mật khẩu tạm.** Admin nhập tên, email công ty và vai trò; hệ thống sinh mật khẩu tạm,
   hết hạn mặc định 72 giờ (chỉnh theo từng công ty), bắt buộc đổi ở lần đăng nhập đầu.
5. **Owner đầu tiên** là tài khoản `managed` do Operator tạo bằng email công ty, cùng cơ chế mật khẩu tạm.
6. **Mất owner:** Operator cấp lại owner qua API có kiểm soát, sau khi xác minh với người ký hợp đồng. Ghi
   audit nền tảng.
7. **Teams lên Enterprise:** tạo công ty mới và cấp tài khoản mới, không chuyển đổi.

## 3. Mật khẩu tạm

- Sinh bằng CSPRNG, bỏ ký tự dễ nhầm, trả cho admin **một lần**. DB chỉ lưu hash argon2id.
- Cột mới trên `users`: `must_change_password`, `temp_password_expires_at`.
- Hạn mặc định 72 giờ, cài đặt theo công ty trong khoảng 1 giờ đến 7 ngày; giới hạn trên cố định ở backend.
- Đăng nhập bằng mật khẩu tạm: phiên chỉ gọi được API đổi mật khẩu cho tới khi đổi xong. Mật khẩu mới không
  được trùng mật khẩu tạm; công ty bật MFA bắt buộc thì phải bật MFA ngay sau đó.
- Quá hạn thì không đăng nhập được; admin "cấp lại", mật khẩu cũ mất hiệu lực ngay.
- Giới hạn số lần sai theo tài khoản và IP (dùng `auth/rate_limit.py`).
- Audit: `member.account_created`, `member.temp_password_issued`, `member.activated`,
  `member.temp_password_expired`. Không ghi mật khẩu vào log, audit hay kết quả API về sau.
- Nhập CSV trả bảng mật khẩu tạm một lần; giao diện ghi rõ đóng trang là mất.
- Không đánh dấu `email_verified_at` khi đổi mật khẩu lần đầu: mật khẩu đến từ admin, không chứng minh hộp thư.

## 4. Chốt chặn tài khoản `managed`

- Cột `users.account_kind` (`personal` | `managed`) và `users.managed_tenant_id`.
- Hai chốt tập trung: `workspaces.add_member` (không thêm vào tenant khác) và `workspaces.create_workspace`
  (không tạo workspace). Đăng ký, onboarding, OAuth và nhận lời mời đều đi qua hai hàm này.
- Workspace Enterprise tắt lời mời; `POST /workspace/leave` bị chặn với tài khoản `managed`.
- Email phải thuộc domain đã xác minh của công ty, chặn domain email miễn phí (bảng `tenant_domains`).
  Giai đoạn đầu Operator tự xác minh domain khi tạo công ty; DNS TXT tự động làm sau.
- Liên kết GitHub/Google cá nhân: chưa cho phép với tài khoản `managed` (cần chốt lại khi làm cách C).
- Hết hợp đồng: tài khoản `managed` bị khoá chờ, không tự có workspace Starter.

## 5. Phân quyền repo trong Enterprise

- `access_mode` mặc định `manual` (không ai thấy cho tới khi được cấp).
- Nhóm (group): gán nhóm vào repo, cộng thêm ma trận "developer × repo" để admin xem một lượt.
- Chỉ admin và người có `repo_access.role = maintainer` được quét lại; developer thì không.
- Xuất audit CSV/JSON có phân trang.

## 6. Việc phải sửa ở phần hợp tác (E0)

- `login_ips.COMPANY_PLANS = ("enterprise",)`; ngừng ghi `login_ips` cho Teams và xoá dữ liệu IP đã ghi của
  workspace Teams.
- `pricingData.ts` và `mfa-totp-plan.md`: bỏ "MFA bắt buộc" khỏi Teams.
- Teams chỉ còn owner và thành viên (dùng `developer` hiển thị là "Thành viên", không đổi schema). Chặn gán
  `admin`/`read_only` ở Teams, bỏ khoá tài khoản (`is_active`) ở Teams chỉ để lại "gỡ khỏi workspace".
  Dữ liệu hiện có (admin, read_only trong workspace Teams) cần migration chuyển về `developer`; báo trước
  cho người dùng vì mất quyền quản trị.
- Thêm màn hình đồng ý khi vào workspace Teams: nêu rõ những gì được chia sẻ.
- Cập nhật các test hiện có.

**Trạng thái E0 (2026-12-01): đã có code, chưa chạy test, chưa chạy migration.** Đã làm:
`COMPANY_PLANS` chỉ còn Enterprise; `PlanLimits.roles` và `can_suspend_members` (Teams chỉ owner +
developer, không khoá); chặn mời / đổi vai trò / khoá sai gói; ẩn IP trong nhật ký và ẩn lần đăng
nhập gần nhất ở Teams; migration `0021_teams_family`; sửa bảng giá, màn Thành viên và trang nhận
lời mời. Chưa làm: cho **mọi thành viên** xem nhật ký quản trị của Teams (hiện vẫn chỉ owner), và
migration chưa ghi sự kiện audit cho từng người bị đổi vai trò.

**Trạng thái E1 (2026-12-01): đã có code và test (513 test pass, 0 skip).** Đã làm:
- Migration `0022_enterprise_company`: `contact_leads`, `tenant_contracts`, `tenant_domains`; cột
  `users.account_kind`, `managed_tenant_id`, `must_change_password`, `temp_password_expires_at`.
- Form Liên hệ gửi thật tới `POST /api/contact` (lưu `contact_leads`, không lưu IP, giới hạn tần suất).
- API Operator (`api/routers/ops_companies.py`): `GET|PATCH /ops/leads`, `POST /ops/companies` (tạo công ty
  + domain + hợp đồng + owner managed trong một giao dịch), `GET /ops/companies`, `PUT
  /ops/companies/{id}/contract`, `POST /ops/companies/{id}/owners` (cấp lại owner, bắt buộc có lý do).
- Mật khẩu tạm (`auth/managed.py`): sinh CSPRNG, trả một lần, hash argon2id; quá hạn thì đăng nhập trả 403
  `temp_password_expired`; chưa đổi thì API workspace trả 403 `password_change_required`.
- Chốt chặn tài khoản managed: không tạo workspace, không vào workspace khác (`add_member`), không rời công ty.
- Hạn mức theo hợp đồng: `billing/contracts.py::limits_for`, dùng ở `PlanDep`, `/tenant/plan`, đếm seat.
- Giao diện: `/ops/leads`, `/ops/companies`, màn đặt mật khẩu mới trong console (`ForcedPasswordChange`).

Còn thiếu so với kế hoạch E1 / để lại cho giai đoạn sau:
- Domain mới chỉ do Operator xác minh tay (DNS TXT để E4); domain không sửa được sau khi tạo.
- Enterprise chưa tắt lời mời, nên workspace Enterprise vẫn nhận tài khoản cá nhân (E2).
- Chủ công ty tự xoá workspace (`DELETE /workspace`) sẽ xoá luôn tài khoản managed của nhân viên (cascade);
  nên chuyển thao tác này về Operator khi làm E2.
- `ends_at` của hợp đồng mới chỉ ghi nhận, chưa tự hạ gói (E4).
- Chưa mở trình duyệt xem thật các trang `/ops/leads`, `/ops/companies` và màn đổi mật khẩu.

**Trạng thái E2 (2026-12-01): đã có code và test (519 test pass, 0 skip).** Đã làm:
- Admin Enterprise cấp tài khoản (`auth/provisioning.py`, `api/routers/admin_users.py`): `POST
  /admin/members` (một người), `POST /admin/members/bulk` (tối đa 100, mỗi dòng độc lập, lỗi dòng nào
  chỉ báo dòng đó), `POST /admin/users/{id}/temp-password` (cấp lại, thu hồi mọi phiên). Hạn mật khẩu
  tạm lấy từ hợp đồng, chỉnh được từng lần (1–168 giờ). Ghi `member.account_created` và
  `member.temp_password_issued`, không ghi mật khẩu.
- Lời mời bị tắt ở Enterprise; tài khoản cá nhân không vào được workspace Enterprise (`add_member`).
- Khoá tài khoản managed là khoá cả tài khoản (`users.is_active`) và đăng xuất ngay; gỡ khỏi công ty là
  **xoá tài khoản** (email dùng lại được), nhật ký giữ email.
- Chủ công ty không tự xoá workspace Enterprise (403); Operator xoá bằng `DELETE /ops/companies/{id}` (gõ
  đúng tên công ty), nhật ký ghi ở cấp nền tảng.
- Giao diện: trang Thành viên của Enterprise có form cấp tài khoản, nhập CSV, khung mật khẩu tạm một lần
  (kèm tải CSV), nhãn "Chờ kích hoạt", nút "Cấp lại mật khẩu"; Operator có nút Xoá công ty.

Lưu ý: tài khoản managed bị khoá toàn bộ không nhận thư báo (quy ước cũ của `auth/notify.py`). Test cũ
dựa vào lời mời ở Enterprise đã chuyển sang cấp tài khoản (`test_auth_api.invite_and_accept` tự chọn
đường theo gói), test "IP ở nhà" đổi vì nhân viên không còn workspace riêng để chuyển sang.

**Trạng thái E3 (2026-12-02): đã có code và test (525 test pass, 0 skip).** Đã làm:
- Repo mới của workspace Enterprise mặc định `manual` (`routers/repos.py::default_access_mode`); repo cũ
  đưa về manual bằng `POST /admin/access/lockdown`.
- Nhóm thành viên (migration `0023_access_groups`: `member_groups`, `member_group_members`,
  `repo_group_access`; `api/routers/admin_access.py`): tạo / đổi tên / xoá nhóm, thêm bớt thành viên,
  cấp quyền viewer hoặc maintainer của cả nhóm trên repo. Quyền hiệu lực là mức cao nhất trong quyền cấp
  riêng và quyền qua nhóm (`auth/rbac.py::repo_role_of`); thành viên rời công ty thì rời nhóm (FK cascade).
- Chỉ owner/admin và người có quyền maintainer mới quét lại repo ở Enterprise (`PlanLimits.members_can_rescan
  = False`); các gói khác giữ nguyên.
- Ma trận `GET /admin/access-matrix`: mỗi nhân viên thấy repo nào, mức nào, do đâu (cấp riêng, tên nhóm,
  hay cả workspace). Owner/admin không có trong ma trận vì luôn thấy mọi repo.
- Xuất nhật ký `GET /admin/audit/export` (CSV hoặc JSON, lọc theo thời gian và loại sự kiện, tối đa 50.000
  dòng, chống công thức Excel/Sheets ở CSV); mỗi lần xuất ghi `audit.exported`.
- Giao diện: trang `/console/access` (nhóm, ma trận, khoá chặt), nút xuất CSV/JSON ở trang Nhật ký.

Chưa làm: quyền theo nhóm cho Teams (cố ý, Teams không có nhóm); gán nhiều repo cho nhóm cùng lúc;
xuất nhật ký theo luồng (hiện đọc hết vào bộ nhớ, giới hạn 50.000 dòng); chưa mở trình duyệt xem trang mới.

**Trạng thái E4 (2026-12-02): đã có code và test backend (532 test pass, 0 skip).** Đã làm:
- Hợp đồng hết hạn (`billing/contracts.py::contract_status`, `auth/policy.py`): active, expiring (còn dưới
  30 ngày), grace (đã hết hạn, ân hạn 14 ngày, vẫn dùng bình thường kèm cảnh báo), expired (khoá chờ: mọi API
  workspace trả 403 `contract_expired`, dữ liệu nguyên vẹn, tài khoản không rơi về Starter). Trạng thái tính
  theo thời gian ở mỗi request, không cần job nền để khoá. Operator gia hạn (đổi `ends_at`) là mở lại ngay.
- Thư nhắc owner ở mốc 30 ngày, 7 ngày và khi hết hạn, mỗi mốc một lần mỗi kỳ hạn:
  `python -m explorer.cli contracts-sweep` (cần cron hoặc scheduler của nơi triển khai gọi định kỳ).
- Chính sách công ty (`tenant_policies`, `GET|PUT /admin/policy`): bắt buộc MFA (thành viên chưa bật bị
  403 `mfa_setup_required`, vẫn tự thiết lập được) và thời gian tối đa của phiên (1–720 giờ).
- Tài khoản managed không liên kết được GitHub/Google cá nhân.
- Domain công ty xác minh bằng bản ghi TXT `_cbx-verify.<domain>` (`/admin/domains`, tra DNS qua
  DNS-over-HTTPS, cấu hình `DNS_DOH_URL`). Chỉ domain đã xác minh mới duy nhất toàn hệ thống; domain
  chưa xác minh không chiếm chỗ.
- Operator: danh sách công ty có trạng thái hợp đồng, `?within_days=` để xem hợp đồng sắp hết, sửa
  `ends_at` ở nút Sửa hạn mức.
- Giao diện: màn khoá hợp đồng, màn bắt buộc bật MFA, dải cảnh báo hợp đồng, thẻ Chính sách và Domain ở
  trang Nhóm, quyền repo & chính sách.

Chưa làm / lưu ý: `ends_at` chưa tự đổi `tenants.plan` (khoá chờ là trạng thái tính ra, không hạ gói); chưa
yêu cầu nhập lại mã MFA cho thao tác nhạy cảm; chưa test việc chặn liên kết GitHub/Google của tài khoản
managed bằng luồng OAuth giả; giao diện E1–E4 chưa được mở trong trình duyệt.

## 7. Giai đoạn

| Giai đoạn | Nội dung |
|---|---|
| E0 | Sửa phần hợp tác (mục 6). Giá trị độc lập, làm trước |
| E1 | Form Liên hệ nối backend; `contact_leads`; Operator tạo công ty Enterprise (`tenant_contracts`, `limits_for(tenant)`, domain, owner `managed`); API Operator cấp lại owner |
| E2 | Tài khoản `managed` (mục 3, 4): tạo, cấp lại mật khẩu, khoá, nhập CSV |
| E3 | Phân quyền repo chặt (mục 5) |
| E4 | MFA bắt buộc, hạn phiên, hết hợp đồng, DNS TXT |
| Sau | SSO (OIDC trước), SCIM, KMS BYOK, VPC |

Mọi bảng mới mang `tenant_id`; test `tenant_isolation` cho từng API mới. Migration số `0021` trở đi (`0020` là migration avatar).
`core/plans.py` và `pricingData.ts` phải đổi cùng nhau.

## 8. Rủi ro

- `check_new_member` và `ensure_seat_available` đọc `Tenant.plan`; quên chuyển sang `limits_for` thì hợp đồng
  không có hiệu lực mà không báo lỗi.
- Mật khẩu tạm đi qua kênh ngoài hệ thống (admin giao tay); chấp nhận, giảm bằng hạn ngắn và bắt đổi.
- E0 đổi hành vi code đang chạy (vai trò, IP); cần thông báo cho người dùng Teams hiện có.
