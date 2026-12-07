# IP đăng nhập

Code: `backend/src/explorer/auth/login_ips.py`, migration `0016_login_ips`.

## Ai thấy gì

| Người xem | Thấy | Ở đâu |
|---|---|---|
| Tài khoản cá nhân (không thuộc workspace công ty nào) | IP đầy đủ các phiên của mình, tự chọn hiện hoặc ẩn (mặc định ẩn) | Cài đặt tài khoản → Bảo mật, `GET/PUT /api/me/login-ips` |
| Thành viên của workspace công ty | Chỉ phần đuôi IP của mình (`*.*.*.23`, IPv6 giữ nhóm cuối), không mở được | Như trên; `PUT` trả 409 `company_managed` |
| Owner/admin workspace công ty | IP đầy đủ của từng thành viên, chỉ IP lúc người đó làm việc trong workspace này | Console → IP đăng nhập, `GET /api/admin/login-ips` |

- Workspace công ty: chỉ gói **Enterprise**. Starter, Pro và Teams là cá nhân / hợp tác (Teams
  kiểu Google Family, xem `enterprise-plan.md`): không ghi và không cho chủ nhà xem IP của thành
  viên, kể cả trong nhật ký hoạt động (`audit_events.ip` bị ẩn ở Teams). Migration
  `0021_teams_family` xoá IP đã ghi của các workspace Teams.
- Admin không thấy IP của owner (cùng quy tắc với quản lý thành viên); owner thấy tất cả.
- Mỗi lần owner/admin mở danh sách được ghi sự kiện `member.login_ips_viewed` vào nhật ký.
- Tài khoản vừa thuộc workspace công ty vừa có workspace riêng: chỉ thấy phần đuôi ở mọi
  phiên của mình (che theo tài khoản, không theo từng phiên). Đơn giản và không lộ nhiều hơn.

## Lưu trữ

- `sessions.login_ip`, `sessions.last_ip`: IP lúc đăng nhập và gần nhất của phiên.
- `login_ips (tenant_id, user_id, session_id, ip, first_seen_at, last_seen_at)`: chỉ ghi khi
  phiên đang mở workspace công ty. Một người làm cho nhiều công ty thì mỗi công ty chỉ có IP
  của phần việc trong công ty đó.
- IP được ghi cho một workspace công ty chỉ khi request dùng dữ liệu của workspace đó (đi
  qua `api/deps.py::get_principal`: repo, đồ thị, thành viên...). Request cấp tài khoản
  (`/api/me`, danh sách / tạo / chuyển workspace, đăng nhập) không ghi. Ví dụ: mở app ở nhà
  khi phiên còn đang chọn workspace công ty rồi chuyển ngay sang workspace riêng thì IP ở nhà
  không bị ghi cho công ty; xem repo công ty từ nhà thì có.
- Cùng (workspace, phiên, IP) chỉ cập nhật `last_seen_at` tối đa một lần mỗi giờ
  (`sessions.ip_noted*` giữ lần ghi gần nhất); request khác không ghi DB.
- Giữ `login_ip_retention_days` (mặc định 90) ngày kể từ lần cuối thấy; dọn khi có người đăng
  nhập (không cần job nền).

## Giới hạn

- IP là "IP máy chủ thấy". Uvicorn chạy `--no-proxy-headers`; `api/client_ip.py` chỉ tin
  một header do proxy biên ghi đè (`CLIENT_IP_HEADER`, Railway: `X-Real-IP`, phải xuất hiện
  đúng một lần và là IP hợp lệ), không đọc `X-Forwarded-For`. Request đi qua rewrite của Vercel
  thì IP ghi được là IP máy của Vercel, không phải của người dùng.
- Workspace nâng lên Enterprise: chỉ ghi IP từ request sau khi nâng gói, không ghi ngược quá khứ.
- Một request bị từ chối vì thiếu quyền (ví dụ developer gọi API admin) vẫn là request trong
  workspace đó nên IP vẫn được ghi.
- Nhật ký hoạt động (`audit_events.ip`) vẫn lưu IP đầy đủ của người thực hiện và hiện cho
  owner/admin, như trước.
- Chính sách bảo mật (trang Legal) cần nêu việc thu thập IP, mục đích, thời hạn giữ và việc
  admin công ty xem được.
