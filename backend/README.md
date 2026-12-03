# Backend

Backend của Codebase Explorer gồm hai tiến trình dùng chung một package Python `explorer`: **API** (FastAPI) và **worker** (quét repo, phân tích, ghi đồ thị). Tài liệu này mô tả cách cài đặt, cấu trúc mã và các quy ước. Thiết kế tổng thể nằm trong tài liệu "Bản Phân Tích Hệ Thống" (xem `../docs/design/`).

> **Trạng thái hiện tại (core):** đã có đường ống phân tích cho Python, Java và TypeScript/JavaScript (quét toàn bộ một thư mục cục bộ hoặc một repo GitHub tại một commit), lưu đồ thị vào PostgreSQL và API đọc cây, đồ thị, impact, code. Đã có đăng nhập (email và mật khẩu, GitHub, Google), phiên bằng cookie, nhiều workspace, vai trò và quyền xem theo repo. Repo GitHub private đọc qua GitHub App. Chưa có hàng đợi, worker riêng, cập nhật gia tăng, mã hóa KMS, SSE: quét vẫn chạy đồng bộ trong request. Các mục bên dưới ghi rõ phần nào đã có và phần nào là thiết kế.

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
| `DATABASE_URL` | Chuỗi kết nối PostgreSQL. Cục bộ với Docker: `postgresql://explorer:explorer@localhost:5433/explorer` |
| `TEST_DATABASE_URL` | DB riêng cho test integration (tên DB phải chứa `test`, vì test xóa sạch bảng). Không đặt thì các test cần DB bị bỏ qua |
| `LOCAL_SCAN_ENABLED` | Mặc định `true`: cho phép `POST /api/repos` quét một thư mục trên máy chạy backend. Đặt `false` khi triển khai |
| `DEV_USER_EMAIL`, `DEV_TENANT_SLUG` | Tài khoản test dùng khi request không có cookie phiên, chỉ trên máy cục bộ và khi `DEV_AUTH_FALLBACK` bật (mặc định `test@codebase-explorer.local`, `dev`) |
| `AWS_REGION` | Vùng AWS cho SQS và KMS |
| `SQS_QUEUE_URL`, `SQS_DLQ_URL` | Hàng đợi job và hàng đợi dead-letter |
| `GITHUB_APP_ID` | ID của GitHub App |
| `GITHUB_APP_PRIVATE_KEY_SECRET_ID` | Tên bí mật chứa khóa riêng của GitHub App |
| `GITHUB_WEBHOOK_SECRET_ID` | Tên bí mật dùng xác thực chữ ký webhook |
| `SESSION_SECRET_ID` | Tên bí mật dùng ký phiên đăng nhập |

Trên môi trường thật, các bí mật nằm trong AWS Secrets Manager. Biến môi trường chỉ chứa tên hoặc ID để tìm chúng, không chứa giá trị bí mật.

## Chạy

Khởi động PostgreSQL cục bộ (từ thư mục gốc dự án). Container mở cổng **5433** trên máy, vì 5432 có thể đã bị một Postgres khác dùng:

```
docker compose up -d db
docker compose exec db psql -U explorer -d explorer -c "CREATE DATABASE explorer_test"   # một lần, cho test
```

Các lệnh sau chạy trong thư mục `backend` (Linux: thay `.venv\Scripts\python` bằng `.venv/bin/python`):

```
.venv\Scripts\python -m alembic upgrade head                 # tạo bảng
.venv\Scripts\python -m explorer.cli seed                    # tạo tenant và tài khoản test
.venv\Scripts\python -m explorer.cli scan D:\code\my-repo    # quét một thư mục (tùy chọn --name)
.venv\Scripts\python -m explorer.cli repos                   # liệt kê repo đã quét
.venv\Scripts\python -m uvicorn explorer.api.main:app --reload --port 8000
```

Mở `http://localhost:8000/docs` để thử API. Frontend gọi `/api` và Vite chuyển tiếp tới `localhost:8000`.

Chạy thử đường ống phân tích mà không cần DB: `.venv\Scripts\python -m explorer.analysis THƯ_MỤC [--json out.json]`.

Worker riêng (`explorer/worker/main.py`) chưa có: hiện quét chạy đồng bộ trong CLI hoặc trong request `POST /api/repos`, `POST /api/repos/github`.

Nếu uvicorn báo `WinError 10013`, cổng 8000 đang bị tiến trình khác giữ (`netstat -ano | findstr :8000`).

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
│   ├── store/             models, generation, queries/ (tree, graph, impact, tests_for, file_neighbors, trace, architecture, dead_code, changes, variables)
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
2. **`parsing/<ngôn ngữ>/`** (`python`, `java`, `typescript`): dùng tree-sitter trích node (thư mục, file, class, hàm), biến, lời gọi và import. Mỗi họ ngôn ngữ cài `Language` trong `languages/` và tự resolve lời gọi của mình.
3. **`resolve/`**: resolve lời gọi và import thành cạnh, gắn mức tin cậy cho cạnh suy đoán.
4. **`incremental/`**: so SHA để chỉ xử lý file đổi, lưu lời gọi thô (`refs`) để resolve lại khi file khác đổi.
5. **`graph_buffer/`**: gom kết quả rồi ghi một generation mới, sau đó chuyển con trỏ trong một giao dịch.

Luồng cập nhật: webhook push, API kiểm tra chữ ký và nhánh, đẩy job vào SQS, worker tải code, phân tích, ghi generation mới, phát NOTIFY, API đẩy SSE.

**Core hiện có** (`analyze(thư_mục) -> Graph` trong `analysis/pipeline.py`):

- `discover/`: lọc file theo đuôi của các ngôn ngữ đã đăng ký (`.py`, `.java`, `.ts .tsx .mts .cts .js .jsx .mjs .cjs`), bỏ `.venv`, `node_modules`..., không đi theo symlink, giới hạn 5 MB mỗi file và 20.000 file. `safe_extract.py` giải nén tarball GitHub an toàn. `code_reader.py` đọc đoạn code theo dòng cho API (chặn `..` và symlink).
- `parsing/python/`, `parsing/java/`, `parsing/typescript/`: node và lời gọi, import. Lời gọi chỉ resolve trong cùng họ ngôn ngữ. Biến chỉ dùng nội bộ khi resolve, chưa lưu.
- `resolve/`: heuristic theo tên (port từ spike tuần 1, xem `spike/week1-treesitter/README.md`). Mức tin cậy cạnh CALLS:
  - `high`: tìm qua phạm vi, import, self/super.
  - `medium`: suy kiểu nhẹ, hoặc đoán theo tên có một ứng viên.
  - `low`: ambiguous (2 đến 5 ứng viên, mỗi ứng viên một cạnh), hoặc đoán theo tên method trùng method builtin (`items.append()` khớp method `append` duy nhất của repo).
  - Lời gọi ambiguous hơn 5 ứng viên không vẽ thành cạnh mà lưu vào `refs`.
  - **Mức tin cậy chưa được kiểm chứng bằng nhãn** (xem `spike/week1-treesitter/ACCURACY.md`).
- Cạnh ngoài CALLS và IMPORTS (đều do `graph.py` thêm):
  - `MCP_CALLS`, `DISPATCHES`: lời gọi tool MCP theo tên, qua node ảo.
  - `USES_FIXTURE`: hàm `test*` hoặc fixture yêu cầu một fixture pytest qua tên tham số (tìm trong cùng file, rồi `conftest.py` gần nhất). Mức medium. Được tính là cạnh gọi, nên impact, `tests-for` và `trace` đi qua fixture.
  - `INHERITS`: class tới lớp cha trong repo. Không phải cạnh gọi.
  - `OVERRIDES` (Java, TS/JS): method tới method cùng tên của lớp cha trong repo mà nó ghi đè.
  - `REFERENCES`: nơi nhắc tới hàm của repo mà không gọi. Python và TS/JS: mọi vị trí giá trị (đối số như `Depends(f)`, `return f`, giá trị trong dict hay object, phần tử list, phép gán, decorator, `self.m`/`this.m`), tìm qua phạm vi, import hoặc `self`/`this`. Java: chỉ tham chiếu method `Foo::bar`, `Foo::new`. Không phải cạnh gọi; dùng để biết hàm có được dùng.
- `discover/git_head.py` đọc commit đang checkout từ `.git` (không chạy lệnh git), kể cả khi thư mục quét là thư mục con của repo.
- `graph.py`: ID node là đường dẫn tương đối (thư mục, file) hoặc `<file>::<tên trong file>` (`app/core.py::Engine.run`). Quan hệ chứa nằm ở `parent_id`, không thành cạnh.
- `graph_buffer/writer.py`: xóa đồ thị cũ của repo rồi ghi lại trong một giao dịch. Chưa có generation và `incremental/`.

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

**Core hiện có** (migration `0001_core_graph` tới `0028_notifications` trong `migrations/versions/`; bảng hiện hành xem `src/explorer/store/models.py`): đồ thị gồm `repos` (kèm `source_path` hoặc nguồn GitHub, `commit_sha` và `pipeline_version` của lần quét gần nhất, `status`, `stats`), `nodes` (kèm `is_test`), `edges` (CALLS, IMPORTS, MCP_CALLS, DISPATCHES, USES_FIXTURE, INHERITS, OVERRIDES, REFERENCES, kèm `confidence` và `lines`), `refs` (lời gọi ambiguous quá nhiều ứng viên, kèm danh sách ứng viên); ngoài ra có tài khoản, workspace (`memberships`), phiên, lời mời, audit, gói giá và thông báo. Chưa có `variables`, `repo_branches` và generation. Bảng đồ thị dùng khóa ghép `(tenant_id, repo_id, ...)`, nên một cạnh không thể trỏ sang node của tenant khác.

Quy tắc dữ liệu:

- Không lưu nội dung code, chỉ lưu con trỏ gồm file, dòng và SHA.
- Tên file, class, hàm lưu rõ. Tên biến lưu dạng mã hóa bằng khóa dữ liệu của công ty.
- Mỗi cặp (repo, nhánh) có generation riêng. Ghi phiên bản mới rồi mới chuyển con trỏ, nên người đang xem không thấy đồ thị nửa cũ nửa mới.
- ID node ổn định, dựa trên đường dẫn và tên đầy đủ theo phạm vi, không chứa số dòng.

## API

**Core hiện có**, mọi route dưới `/api`. Request cần cookie phiên (đăng nhập qua `/api/auth/...`); cookie sai hoặc hết hạn trả 401. Trên máy cục bộ, request không có cookie chạy dưới tài khoản test khi `DEV_AUTH_FALLBACK` bật (mặc định). Bảng dưới chỉ liệt kê API đọc đồ thị; các router khác (auth, me, admin, github, billing, ops...) nằm trong `src/explorer/api/routers/`. ID node có `/` và `::` và chỉ duy nhất trong một repo, nên được truyền qua query `node`:

| Endpoint | Việc |
|---|---|
| `GET /health`, `GET /me` | Kiểm tra server; tài khoản hiện tại (`"auth"` là `"session"`, hoặc `"test-account"` khi chạy dưới tài khoản test) |
| `GET /repos`, `GET /repos/{id}` | Danh sách, thông tin repo (kèm `stats`, `commit_sha` là commit mà đồ thị được dựng từ đó, và `pipeline_version`) |
| `POST /repos` `{path, name?}` | Thêm thư mục trên máy chạy backend và quét đồng bộ (cần `LOCAL_SCAN_ENABLED`) |
| `POST /repos/github` `{url, ref?, name?}` | Thêm repo GitHub (`https://github.com/<owner>/<repo>`) và quét đồng bộ tại một commit (cần `GITHUB_SCAN_ENABLED`). Repo private đọc qua installation của GitHub App mà workspace đã kết nối |
| `POST /repos/{id}/scan` | Quét lại |
| `GET /repos/{id}/tree?parent=` | Con trực tiếp của `parent` (mặc định gốc `.`), kèm `has_children` |
| `GET /repos/{id}/search?q=&limit=20` | Tìm file, class, hàm theo tên (không phân biệt hoa thường; tên trùng hoặc bắt đầu bằng chuỗi tìm xếp trước) |
| `GET /repos/{id}/node?node=` | Thông tin một node |
| `GET /repos/{id}/graph?node=&depth=1&min_confidence=low&imports=false&inherits=false&members=true` | Ai gọi node và node gọi ai trong `depth` bước (1..10), kèm `refs`. Với class và file, `members=true` xuất phát từ cả method/hàm bên trong (lời gọi gắn vào hàm chứa nó, không gắn vào class); danh sách đó trả về ở `members`. Thư mục trả 400 |
| `GET /repos/{id}/impact?node=&depth=5&min_confidence=medium&limit=200` | Node bị ảnh hưởng khi sửa node (và mọi node bên trong), kèm `possible_refs`; cắt theo `limit`. `affected_tests_total` là số bài test bị ảnh hưởng, `affected_entries` là số node điểm vào theo tên decorator (`{"router.get": 3, "mcp.tool": 1}`); cả hai tính trên toàn bộ vùng ảnh hưởng, không phụ thuộc `limit` |
| `GET /repos/{id}/tests-for?node=&depth=5&min_confidence=medium&limit=200` | Bài test đi tới node (và mọi node bên trong) qua cạnh gọi, kèm `distance` và `confidence` (ngưỡng cao nhất mà test vẫn tới được). Liên kết tĩnh, không phải độ phủ khi chạy; `limitations` liệt kê giới hạn của cách nhận diện test |
| `GET /repos/{id}/file-neighbors?node=&min_confidence=medium` | `outgoing`: file mà file này phụ thuộc vào; `incoming`: file phụ thuộc vào nó. Gộp cạnh IMPORTS, cạnh gọi giữa hai file và đường qua node MCP (`via_mcp`). `node` không phải file trả 400 |
| `GET /repos/{id}/trace?source=&target=&depth=5&min_confidence=medium&k_paths=5` | Tối đa `k_paths` (1..20) đường gọi ngắn nhất từ `source` tới `target`; `distance` là `null` nếu không có đường trong `depth` bước. File và class tính cả node bên trong. Thư mục, hoặc nguồn và đích chứa nhau, trả 400 |
| `GET /repos/{id}/architecture?min_confidence=medium&limit=20` | Tổng quan repo: số node và cạnh theo loại, số bài test, số điểm vào theo decorator, điểm nóng theo fan-in (không gồm code hỗ trợ test), và các vòng import giữa file |
| `GET /repos/{id}/dead-code?limit=200` | Hàm và method không có cạnh gọi hay cạnh REFERENCES nào tới, trừ điểm vào (decorator đã biết, `main`, method vòng đời React trong file TS/JS...) và code hỗ trợ test (file test, thư mục `tests`/`test`/`__tests__`/`e2e`, `conftest.py`). **Ứng viên để xem lại, không phải kết luận**: `limitations` liệt kê các trường hợp báo sai đã biết |
| `POST /repos/{id}/changes` `{files: [{path, lines?: [[đầu, cuối]]}], depth?, min_confidence?, limit?}` | Từ các dòng đã sửa (ví dụ lấy từ `git diff --unified=0`) tới node bị sửa (`changed`), vùng ảnh hưởng (`affected`), bài test liên quan (`affected_tests`, `changed_tests`) và điểm vào. Số dòng phải khớp với phiên bản đã quét (`commit_sha` của repo). Không truyền `lines` nghĩa là cả file |
| `GET /repos/{id}/code?node=` | Code của node, đọc từ thư mục nguồn (tối đa 2.000 dòng). Thư mục trả 400 |

Mọi node trả về có `is_test`, tính lúc quét và lưu trong DB (`analysis/test_detection.py`). Kiểu pytest: hàm `test*` cấp module hoặc method `test*` của class `Test*`, trong file `test_*.py` hoặc `*_test.py`. Kiểu unittest: method `test*` của class kế thừa (trực tiếp hoặc qua lớp cha trong repo) một lớp có tên kết thúc bằng `TestCase`, trong file `test*.py`. Thư mục `fixtures` bị loại.

Lỗi: 404 cho repo hoặc node không có (hay thuộc tenant khác, không phân biệt), 400 cho node không dùng được với truy vấn (ví dụ thư mục), 422 cho tham số sai.

Thiết kế đầy đủ (khi có auth):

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
$env:TEST_DATABASE_URL = "postgresql://explorer:explorer@localhost:5433/explorer_test"   # PowerShell
.venv\Scripts\python -m pytest
```

Không đặt `TEST_DATABASE_URL` thì chỉ chạy `tests/unit/`, các test cần DB bị bỏ qua. Fixture chạy `alembic upgrade head` trên DB test và xóa sạch bảng trước mỗi test.

Hai nhóm kiểm thử quan trọng nhất:

- **`tests/tenant_isolation/`**: đảm bảo người dùng của công ty này không đọc được dữ liệu của công ty khác (đã có cho core).
- **`tests/incremental_vs_full/`**: so kết quả cập nhật gia tăng với quét đầy đủ để phát hiện đồ thị bị lệch (chưa có, vì chưa có cập nhật gia tăng).

Kiểm tra mã: `ruff check src tests migrations` và `mypy src tests migrations`.

## Quy ước và bảo mật

- Mọi truy vấn dữ liệu đi qua `tenancy/`.
- Không ghi code, token hay tên ký hiệu vào log (`core/logging_redaction.py`).
- Bí mật chỉ nằm trong Secrets Manager. Không đặt bí mật trong mã hay trong `.env.example`.
- Mật khẩu chỉ lưu dạng hash. Admin phát mật khẩu tạm hoặc link mời dùng một lần, người dùng phải đổi ở lần đăng nhập đầu.
- Khi khóa KMS bị thu hồi, repo chuyển sang trạng thái `key_revoked` và không thử lại.
- Code tạm trên worker bị xóa sau mỗi job.
