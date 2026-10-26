# Backend

Backend của Codebase Explorer gồm hai tiến trình dùng chung một package Python `explorer`: **API** (FastAPI) và **worker** (quét repo, phân tích, ghi đồ thị). Tài liệu này mô tả cách cài đặt, cấu trúc mã và các quy ước. Thiết kế tổng thể nằm trong tài liệu "Bản Phân Tích Hệ Thống" (xem `../docs/design/`).

> **Trạng thái hiện tại:** mới có khung thư mục và cấu hình. Các module bên dưới chưa có mã. Các lệnh chạy API và worker ở mục "Chạy" áp dụng khi các file tương ứng đã được viết.

## Mục lục

1. [Yêu cầu](#yêu-cầu)
2. [Cài đặt](#cài-đặt)
3. [Cấu hình](#cấu-hình)
4. [Chạy](#chạy)
5. [Cấu trúc thư mục](#cấu-trúc-thư-mục)
6. [Đường ống phân tích](#đường-ống-phân-tích)
7. [Mô hình dữ liệu](#mô-hình-dữ-liệu)
8. [API](#api)
9. [Kiểm thử](#kiểm-thử)
10. [Quy ước và bảo mật](#quy-ước-và-bảo-mật)

## Yêu cầu

- Python 3.12 trở lên.
- PostgreSQL 16 (dùng Docker cho môi trường cục bộ, xem `../docker-compose.yml`).
- Tài khoản AWS cho SQS và KMS khi chạy thật. Khi phát triển có thể dùng `moto` để giả lập.
- Một GitHub App đã đăng ký, khi làm tới phần đọc repo và webhook.

## Cài đặt

Cách nhanh, từ thư mục gốc dự án (PowerShell):

```
powershell -ExecutionPolicy Bypass -File scripts\dev\setup.ps1
```

Cách thủ công, trong thư mục `backend`:

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

Hoặc cài như một package: `pip install -e ".[dev]"`. Hai cách cho cùng kết quả vì `requirements.txt` và `pyproject.toml` liệt kê cùng thư viện. Khi thêm thư viện, sửa cả hai file.

## Cấu hình

Cấu hình đọc từ biến môi trường. Với máy cục bộ, dùng file `.env` ở thư mục gốc dự án (đã nằm trong `.gitignore`, không commit). `.env.example` liệt kê các tên biến.

| Biến | Ý nghĩa |
|---|---|
| `DATABASE_URL` | Chuỗi kết nối PostgreSQL |
| `AWS_REGION` | Vùng AWS cho SQS và KMS |
| `SQS_QUEUE_URL`, `SQS_DLQ_URL` | Hàng đợi job và hàng đợi dead-letter |
| `GITHUB_APP_ID` | ID của GitHub App |
| `GITHUB_APP_PRIVATE_KEY_SECRET_ID` | Tên bí mật chứa khóa riêng của GitHub App |
| `GITHUB_WEBHOOK_SECRET_ID` | Tên bí mật dùng xác thực chữ ký webhook |
| `SESSION_SECRET_ID` | Tên bí mật dùng ký phiên đăng nhập |

Trên môi trường thật, các bí mật nằm trong AWS Secrets Manager. Biến môi trường chỉ chứa tên hoặc ID để tìm chúng, không chứa giá trị bí mật.

## Chạy

Khởi động cơ sở dữ liệu cục bộ:

```
docker compose up -d db
```

Áp dụng migration (khi đã có):

```
alembic upgrade head
```

Chạy API (khi `explorer/api/main.py` đã định nghĩa `app`):

```
uvicorn explorer.api.main:app --reload --port 8000
```

Chạy worker (khi `explorer/worker/main.py` đã có điểm vào):

```
python -m explorer.worker.main
```

Frontend gọi `/api` và Vite chuyển tiếp tới `localhost:8000`.

## Cấu trúc thư mục

```
backend/
├── pyproject.toml, requirements*.txt, alembic.ini, Dockerfile
├── migrations/            Alembic: env.py và versions/
├── src/explorer/
│   ├── api/               FastAPI
│   │   ├── main.py, deps.py
│   │   └── routers/       auth, me, repos, admin_users, admin_key, nodes, events, webhooks
│   ├── core/              config, errors, logging_redaction
│   ├── auth/              passwords (argon2id), sessions, rbac, mfa
│   ├── tenancy/           context, repository_base (lọc tenant_id)
│   ├── crypto/            kms_client, envelope, data_key_cache
│   ├── github/            app_auth, webhook_verify, tarball, contents
│   ├── jobs/              queue (SQS), coalesce, retry_dlq
│   ├── worker/            main, scan_orchestrator
│   ├── analysis/          đường ống phân tích (xem mục sau)
│   ├── store/             models, generation, queries/ (tree, graph, impact, variables)
│   └── realtime/          sse, listen_notify
└── tests/
    ├── unit/
    ├── integration/
    ├── tenant_isolation/        kiểm thử chéo tenant
    ├── incremental_vs_full/     so cập nhật gia tăng với quét đầy đủ
    └── fixtures/python_repos/   repo Python mẫu
```

Vai trò từng thư mục:

- **`api/`**: nhận request, kiểm tra quyền, gọi xuống `store/` và `tenancy/`. Router không truy vấn cơ sở dữ liệu trực tiếp.
- **`auth/`**: mật khẩu băm bằng argon2id, phiên đăng nhập lưu trong PostgreSQL, vai trò admin và developer, MFA. Tài khoản do admin công ty tạo, nhân viên không tự đăng ký.
- **`tenancy/`**: mọi truy vấn đi qua lớp này để luôn lọc theo `tenant_id` và quyền xem theo repo.
- **`crypto/`**: gọi KMS của công ty (BYOK) để lấy khóa dữ liệu, mã hóa và giải mã tên biến theo kiểu mã hóa phong bì, giữ khóa đã giải mã trong bộ nhớ trong thời gian ngắn.
- **`github/`**: xác thực GitHub App bằng installation token, kiểm tra chữ ký webhook, tải tarball, đọc nội dung file theo SHA.
- **`jobs/`**: đẩy và nhận job qua SQS, gộp job theo cặp (repo, nhánh), thử lại có giới hạn rồi chuyển vào dead-letter queue.
- **`worker/`**: nhận job và điều phối một lần quét.
- **`store/`**: mô hình dữ liệu, chuyển con trỏ generation, các truy vấn đồ thị bằng recursive CTE có giới hạn độ sâu.
- **`realtime/`**: gửi sự kiện SSE xuống trình duyệt khi worker phát NOTIFY.

## Đường ống phân tích

Nằm trong `src/explorer/analysis/`, chạy theo thứ tự:

1. **`discover/`**: lọc file, giải nén tarball an toàn (chặn zip-slip và symlink), áp giới hạn kích thước và thời gian.
2. **`parsing/python/`**: dùng tree-sitter trích node (thư mục, file, class, hàm), biến, lời gọi và import.
3. **`resolve/`**: resolve lời gọi và import thành cạnh, gắn mức tin cậy cho cạnh suy đoán.
4. **`incremental/`**: so SHA để chỉ xử lý file đổi, lưu lời gọi thô (`refs`) để resolve lại khi file khác đổi.
5. **`graph_buffer/`**: gom kết quả rồi ghi một generation mới, sau đó chuyển con trỏ trong một giao dịch.

Luồng cập nhật: webhook push, API kiểm tra chữ ký và nhánh, đẩy job vào SQS, worker tải code, phân tích, ghi generation mới, phát NOTIFY, API đẩy SSE.

## Mô hình dữ liệu

PostgreSQL, mọi bảng có `tenant_id`. Các bảng chính:

| Bảng | Nội dung |
|---|---|
| `tenants`, `tenant_keys` | Công ty, installation id của GitHub App, ARN khóa KMS và khóa dữ liệu đã được KMS mã hóa |
| `users`, `memberships` | Tài khoản, mật khẩu đã hash, trạng thái, MFA, vai trò trong tenant |
| `repo_access` | Quyền xem của từng người dùng với từng repo, do admin cấp |
| `repos`, `repo_branches` | Repo và danh sách nhánh theo dõi, SHA đã xử lý, generation hiện hành, trạng thái |
| `nodes`, `variables`, `edges`, `refs` | Đồ thị: node, biến (tên đã mã hóa), cạnh CALLS, IMPORTS, READS, WRITES, lời gọi thô |
| `sessions`, `webhook_deliveries` | Phiên đăng nhập và mã giao hàng webhook |
| `audit_log` | Nhật ký truy cập code và thao tác quản trị |

Quy tắc dữ liệu:

- Không lưu nội dung code, chỉ lưu con trỏ gồm file, dòng và SHA.
- Tên file, class, hàm lưu rõ. Tên biến lưu dạng mã hóa bằng khóa dữ liệu của công ty.
- Mỗi cặp (repo, nhánh) có generation riêng. Ghi phiên bản mới rồi mới chuyển con trỏ, nên người đang xem không thấy đồ thị nửa cũ nửa mới.
- ID node ổn định, dựa trên đường dẫn và tên đầy đủ theo phạm vi, không chứa số dòng.

## API

| Endpoint | Vai trò |
|---|---|
| `POST /auth/login`, `POST /auth/logout`, `POST /auth/change-password`, `GET /me` | Mọi người |
| `GET /repos` | Developer, Admin |
| `POST /repos`, `DELETE /repos/{id}` | Admin |
| `PUT /admin/key`, `GET /admin/key/status` | Admin |
| `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/{id}`, `PUT /admin/users/{id}/repos` | Admin |
| `GET /repos/{id}/tree`, `GET /nodes/{id}/graph`, `GET /nodes/{id}/impact`, `GET /nodes/{id}/variables`, `GET /nodes/{id}/code`, `GET /repos/{id}/events` | Developer, Admin |
| `POST /webhooks/github` | GitHub (xác thực bằng chữ ký) |

Mọi request kiểm tra phiên đăng nhập, tài khoản còn hoạt động, tenant và quyền xem repo trong cơ sở dữ liệu của hệ thống.

## Kiểm thử

```
pytest
```

Hai nhóm kiểm thử quan trọng nhất:

- **`tests/tenant_isolation/`**: đảm bảo người dùng của công ty này không đọc được dữ liệu của công ty khác.
- **`tests/incremental_vs_full/`**: so kết quả cập nhật gia tăng với quét đầy đủ để phát hiện đồ thị bị lệch.

Kiểm tra mã: `ruff check .` và `mypy src`.

## Quy ước và bảo mật

- Mọi truy vấn dữ liệu đi qua `tenancy/`.
- Không ghi code, token hay tên ký hiệu vào log (`core/logging_redaction.py`).
- Bí mật chỉ nằm trong Secrets Manager. Không đặt bí mật trong mã hay trong `.env.example`.
- Mật khẩu chỉ lưu dạng hash. Admin phát mật khẩu tạm hoặc link mời dùng một lần, người dùng phải đổi ở lần đăng nhập đầu.
- Khi khóa KMS bị thu hồi, repo chuyển sang trạng thái `key_revoked` và không thử lại.
- Code tạm trên worker bị xóa sau mỗi job.
