<div align="center">

# 🧭 Codebase Explorer

**Hiểu nhanh một codebase lạ: cây thư mục, class, hàm, biến và ai gọi ai, trong một giao diện duy nhất.**

![Trạng thái](https://img.shields.io/badge/trạng_thái-đang_phát_triển-orange)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-Vite-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![tree-sitter](https://img.shields.io/badge/parser-tree--sitter-4C9A2A)

[Chạy thử](#-chạy-thử-cục-bộ) · [Trạng thái](#-trạng-thái-hiện-tại) · [Kiến trúc](#-kiến-trúc) · [Tài liệu](#-tài-liệu)

</div>

---

## ✨ Dự án làm gì

Bạn nhận một codebase cũ, không tài liệu. Codebase Explorer quét mã nguồn, dựng **đồ thị
quan hệ** giữa thư mục, file, class, hàm và lời gọi, rồi cho bạn trả lời nhanh các câu hỏi
như:

- 🌳 **Cấu trúc:** repo gồm những gì, class và hàm nằm ở đâu?
- 🔗 **Ai gọi ai:** hàm này gọi gì, và được gọi từ đâu?
- 💥 **Sửa chỗ này thì ảnh hưởng gì (impact):** danh sách hàm bị tác động, kèm mức tin cậy.
- 🧪 **Test nào liên quan** tới một hàm?
- 🪦 **Mã chết:** hàm nào có vẻ không ai gọi? (ước lượng, có ghi rõ giới hạn)

Mô hình dùng: một **công ty (tenant)** thuê dịch vụ; quản trị viên cấp tài khoản và quyền xem
theo từng repo cho nhân viên. Dữ liệu của công ty này không lộ sang công ty khác.

> **Lưu ý trung thực:** việc nhận diện lời gọi dựa trên heuristic theo tên và kiểu, mỗi cạnh
> mang một mức tin cậy `high / medium / low`. Đây là công cụ **gợi ý để đọc code nhanh hơn**,
> không phải bằng chứng tuyệt đối. Số đo trong repo là số đo quy mô và tốc độ, **chưa phải
> độ chính xác**.

## 📌 Trạng thái hiện tại

Dự án đang phát triển. Bảng dưới ghi đúng những gì đã có code thật trên nhánh
`main`.

| | Hạng mục | Ghi chú |
|---|---|---|
| ✅ | **Phân tích Python** | tree-sitter → node, lời gọi, import, kế thừa, bài test |
| ✅ | **Phân tích Java** (giai đoạn đầu) | class, method, `CALLS`, `INHERITS`, `OVERRIDES`, `IMPORTS`, nhận diện test |
| ✅ | **Phân tích TypeScript/JavaScript** | `.ts .tsx .js .jsx...`: hàm, class, lời gọi (kể cả JSX), import theo tsconfig, `INHERITS`, `OVERRIDES`, bài test Jest/Vitest/Mocha, điểm vào Next.js và package |
| ✅ | **Truy vấn đồ thị** | cây, đồ thị gọi hàm, impact, test liên quan, file lân cận, trace, kiến trúc, mã chết, thay đổi |
| ✅ | **Cách ly tenant** | repo của tenant khác trả 404, như repo không tồn tại |
| ✅ | **Đăng nhập** | email + mật khẩu, GitHub, Google; xác minh email, lời mời, nhiều workspace; vai trò owner / admin / developer / read-only. Không còn tài khoản demo dựng sẵn |
| ✅ | **Giao diện web** | React: cây, đồ thị, impact, xem code; trang giới thiệu, bảng giá, tài liệu. Không còn chế độ Demo Sandbox |
| ✅ | **Triển khai** | Vercel (giao diện) · Railway (API) · Supabase (PostgreSQL) |
| ✅ | **Nhận repo từ GitHub** | thêm repo công khai theo URL, hoặc repo private qua GitHub App mà workspace đã kết nối (`POST /api/repos/github`). Quét chạy đồng bộ trong request; chưa tự quét lại khi có push. Bản triển khai tắt quét thư mục cục bộ |
| 📋 | Phân tích tăng dần theo push, hàng đợi job, mã hóa BYOK (KMS), cập nhật thời gian thực | mới ở mức thiết kế; thư mục tương ứng còn rỗng |

Chi tiết thiết kế và các câu hỏi chưa chốt nằm ở [`docs/design/`](docs/design/README.md).

## 🏗 Kiến trúc

### Đường ống phân tích

```mermaid
flowchart LR
    A[Repo nguồn] --> B[discover<br/>lọc file, giới hạn,<br/>không theo symlink]
    B --> C[parsing<br/>tree-sitter: node,<br/>lời gọi, import]
    C --> D[resolve<br/>gán mức tin cậy<br/>high / medium / low]
    D --> E[graph<br/>node + cạnh]
    E --> F[(PostgreSQL<br/>đồ thị theo tenant)]
    F --> G[Truy vấn<br/>impact · test · trace ...]
    G --> H[Giao diện React]
```

### Triển khai

```mermaid
flowchart LR
    U[Trình duyệt] --> V[Vercel<br/>giao diện React]
    V -- "/api/* (rewrite)" --> R[Railway<br/>FastAPI]
    R --> S[(Supabase<br/>PostgreSQL)]
    R -. đăng nhập .-> O[GitHub / Google OAuth]
```

Giao diện và API dùng chung một tên miền nhờ rewrite của Vercel, nên cookie phiên không bị
coi là cross-site.

## 🚀 Chạy thử cục bộ

Core hiện có: quét một thư mục mã nguồn trên máy, xem cây, đồ thị gọi hàm, impact và code.
Cần **Docker**, **Python 3.12** (môi trường ở `backend/.venv`) và **Node**.

```bash
docker compose up -d db                                   # Postgres ở cổng 5433
cd backend
.venv\Scripts\python -m alembic upgrade head              # tạo bảng
.venv\Scripts\python -m explorer.cli seed                 # tenant + tài khoản test
.venv\Scripts\python -m uvicorn explorer.api.main:app --reload --port 8000

# terminal khác
cd frontend
npm run dev                                               # http://localhost:5173
```

⚡ **Khởi động nhanh** (làm hết các bước trên, kể cả mở Docker Desktop nếu chưa chạy): bấm
đúp `start-dev.bat` (Windows) hoặc chạy `python scripts/dev/start.py`. `Ctrl+C` để tắt.

`.env` ở thư mục gốc cần:

```env
DATABASE_URL=postgresql://explorer:explorer@localhost:5433/explorer
```

Trên giao diện, nhập đường dẫn một thư mục repo để quét. Chi tiết xem
[`backend/README.md`](backend/README.md).

> ⚠️ **Khi triển khai thật:** đặt `DEV_AUTH_FALLBACK=false`, `COOKIE_SECURE=true`,
> `LOCAL_SCAN_ENABLED=false`. Mặc định cục bộ, request không có phiên chạy dưới tài khoản
> test với quyền admin; chỉ dùng để phát triển.

## 🗂 Cấu trúc thư mục

```text
codebase-explorer/
├── backend/               FastAPI, cùng một package `explorer`
│   ├── src/explorer/
│   │   ├── api/             routers: auth, me, repos, admin_users, nodes ...
│   │   ├── core/            cấu hình, lỗi, che dữ liệu nhạy cảm trong log
│   │   ├── auth/            mật khẩu (argon2), phiên, RBAC, GitHub / Google
│   │   ├── tenancy/         lọc tenant_id ở lớp truy cập dữ liệu
│   │   ├── analysis/        đường ống phân tích (Python, Java, TypeScript/JavaScript)
│   │   ├── store/           mô hình, truy vấn recursive CTE
│   │   ├── github/          tải repo GitHub công khai, đọc file
│   │   ├── mail/ ops/       gửi mail, API vận hành (khoá Operator)
│   │   ├── worker/          điều phối quét, phát hiện commit mới
│   │   └── crypto/ jobs/ realtime/    (mới là khung, chưa có code)
│   ├── migrations/        Alembic
│   └── tests/             unit, integration, tenant_isolation
├── frontend/              React + Vite + TypeScript, chia theo tính năng
├── infra/                 mẫu hạ tầng AWS (dự kiến)
├── spike/                 hai tuần thử nghiệm (tree-sitter, GitHub App + KMS)
├── scripts/               dev, ci, git-hooks
└── docs/                  design, benchmarks, security, ADR
```

## 📏 Số đo quy mô

Chạy đường ống trên các repo công khai (ghim theo commit), PostgreSQL 16 trong Docker:

| Repo | File `.py` | Node | Cạnh | Thời gian quét |
|---|---:|---:|---:|---:|
| requests | 37 | 831 | 1.463 | 0,6 s |
| flask | 83 | 1.691 | 2.425 | 0,8 s |
| fastapi | 1.219 | 8.521 | 13.999 | 5–8 s |
| django | 2.937 | 47.512 | 91.605 | 28 s |

Đây là số đo **quy mô và tốc độ**, không phải độ chính xác. Phương pháp, giới hạn và các lỗi
đã gặp: [`docs/benchmarks/core-public-repos.md`](docs/benchmarks/core-public-repos.md).

## 📚 Tài liệu

- [Backend](backend/README.md): cài đặt, cấu hình, cấu trúc mã, mô hình dữ liệu, API, kiểm thử.
- [Thiết kế](docs/design/README.md) và [câu hỏi mở](docs/design/open-questions.md).
- [Số đo trên repo công khai](docs/benchmarks/core-public-repos.md) và
  [Java giai đoạn 1](docs/benchmarks/java-phase1.md).
- Tham khảo ý tưởng: [codebase-memory-mcp](docs/reference-codebase-memory-mcp.md),
  [Graphify](docs/reference-graphify.md).
- Thử nghiệm: [tuần 1](spike/week1-treesitter/README.md),
  [tuần 2](spike/week2-github-kms/README.md).

## 🧭 Quy ước

- Mọi truy vấn dữ liệu đi qua `tenancy/`, router không truy vấn DB trực tiếp.
- Không lưu nội dung mã nguồn trong DB, chỉ lưu con trỏ file, dòng và metadata cấu trúc.
- Không ghi mã nguồn, token hay tên ký hiệu vào log.
- Bí mật không nằm trong repo; `.env.example` chỉ liệt kê tên biến.
- Nhánh `feature/<tên>`, `fix/<tên>` tách từ `origin/main`; commit theo Conventional Commits.

## 📄 Giấy phép

Chưa chọn giấy phép.
