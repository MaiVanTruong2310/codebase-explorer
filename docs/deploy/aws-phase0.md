# Triển khai trên cloud: Giai đoạn 0 (chuẩn bị code)

Mục tiêu: backend chạy được trong container không có ổ đĩa cố định, và không mở toang khi
đưa lên URL công khai.

> Cập nhật 2026-11-27: nền tảng triển khai trước mắt là **Railway** (backend + Postgres) và
> **Vercel** (frontend), đăng nhập qua Appwrite; AWS (ECS Fargate, RDS) để sau. Phần code
> dưới đây không phụ thuộc nền tảng: Dockerfile đọc cổng từ `$PORT` của Railway.

## Đã làm

| Thay đổi | File |
|---|---|
| Thêm repo GitHub **công khai** theo URL, quét từ tarball của commit trong thư mục tạm rồi xoá | `github/tarball.py`, `worker/scan_orchestrator.py`, `POST /api/repos/github` |
| `/code` của repo GitHub đọc file từ GitHub theo `commit_sha` của đồ thị hiện có | `github/contents.py`, `api/code_source.py` |
| Cột `repos.source_url`, `repos.source_ref`; `source_path` cho phép NULL | migration `0005_repo_github_source` |
| Chặn truy cập tạm bằng HTTP Basic (bật khi đặt `BASIC_AUTH_PASSWORD`) | `api/access_gate.py` |
| Dockerfile dùng chung cho API, migrate (và worker sau này); chạy bằng user thường | `backend/Dockerfile`, `backend/.dockerignore` |

An toàn khi tải mã nguồn: chỉ nhận `https://github.com/<owner>/<repo>` (từ chối URL có
`user:token@`), chỉ giải nén file và thư mục thường (bỏ symlink, hardlink), bỏ entry có
`..` hoặc đường dẫn tuyệt đối, kèm `filter="data"`, giới hạn dung lượng tải về
(`GITHUB_MAX_TARBALL_BYTES`) và dung lượng sau giải nén (gấp 10 lần).

## Biến môi trường

| Biến | Production | Ghi chú |
|---|---|---|
| `DATABASE_URL` | Secrets Manager | `postgresql://...@<rds-endpoint>:5432/explorer?sslmode=require` |
| `LOCAL_SCAN_ENABLED` | `false` | Image đã đặt sẵn `false` |
| `GITHUB_SCAN_ENABLED` | `true` | |
| `GITHUB_MAX_TARBALL_BYTES` | `200000000` | Mặc định 200 MB |
| `BASIC_AUTH_USER` | `explorer` | |
| `BASIC_AUTH_PASSWORD` | Secrets Manager | Để trống thì tắt chặn truy cập |

## Lệnh

```
docker build -t codebase-explorer-backend backend
docker run --rm -e DATABASE_URL=... codebase-explorer-backend python -m alembic upgrade head
docker run --rm -e DATABASE_URL=... codebase-explorer-backend python -m explorer.cli seed
docker run --rm -p 8000:8000 -e DATABASE_URL=... -e BASIC_AUTH_PASSWORD=... \
  codebase-explorer-backend
```

Trên ECS: migrate và seed chạy như task một lần (`aws ecs run-task` với command ghi đè),
không chạy trong lúc khởi động API.

## Giới hạn còn lại (để Giai đoạn 1–2 xử lý)

- **Quét đồng bộ trong request.** ALB mặc định ngắt sau 60 giây không có dữ liệu; đặt
  idle timeout của ALB (và origin read timeout của CloudFront) lên vài phút, và chỉ demo
  với repo vừa và nhỏ. Hàng đợi SQS và worker riêng làm ở Giai đoạn 2.
- **API GitHub không xác thực:** 60 request/giờ cho mỗi IP; mỗi lần quét dùng 2 request
  (nhánh mặc định và commit), mỗi lần mở code dùng 1 request tới
  `raw.githubusercontent.com`. Chỉ đọc repo công khai cho tới khi có GitHub App.
- **HTTP Basic chỉ là lớp chặn tạm**, mặc định tắt (chỉ bật khi đặt `BASIC_AUTH_PASSWORD`).
  Đã có đăng nhập thật nên chỉ dùng khi muốn khoá cả bản demo; khi triển khai thật đặt
  `DEV_AUTH_FALLBACK=false`.
- **Migration:** đã đổi thành `0008_repo_github_source`, nối sau `0007_user_onboarding` (trang hoàn tất hồ sơ).
- `POST /api/repos/github` chỉ admin gọi được và theo hạn mức gói như thêm thư mục.
- Frontend chưa có ô nhập URL GitHub; tạm gọi `POST /api/repos/github` qua `/docs` hoặc
  `curl`.
