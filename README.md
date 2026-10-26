# Codebase Explorer

Dịch vụ giúp developer hiểu nhanh một codebase Python cũ: cây thư mục, class, hàm, biến và quan hệ gọi giữa chúng. Đồ thị tự cập nhật khi nhánh theo dõi có push. Công ty (tenant) thuê dịch vụ; admin công ty cấp tài khoản và quyền xem theo repo cho nhân viên.

Tài liệu thiết kế gốc: "Bản Phân Tích Hệ Thống" (Google Docs). Xem `docs/design/`.

## Tài liệu

- [Backend](backend/README.md): cài đặt, cấu hình, cấu trúc mã, đường ống phân tích, mô hình dữ liệu, API, kiểm thử.
- [Thiết kế](docs/design/README.md) và [câu hỏi mở](docs/design/open-questions.md).
- [Tham khảo codebase-memory-mcp](docs/reference-codebase-memory-mcp.md): điều học được và khác biệt.
- [Spike tuần 1](spike/week1-treesitter/README.md) và [spike tuần 2](spike/week2-github-kms/README.md).

## Cấu trúc

```
codebase-explorer/
├── backend/            FastAPI + worker, cùng một package `explorer`
│   ├── src/explorer/
│   │   ├── api/            routers: auth, me, repos, admin_users, admin_key, nodes, events, webhooks
│   │   ├── core/           cấu hình, lỗi, che dữ liệu nhạy cảm trong log
│   │   ├── auth/           mật khẩu (argon2id), phiên, RBAC admin/developer, MFA
│   │   ├── tenancy/        lọc tenant_id ở lớp truy cập dữ liệu
│   │   ├── crypto/         KMS BYOK, mã hóa phong bì, cache khóa dữ liệu
│   │   ├── github/         GitHub App, xác thực webhook, tarball, đọc nội dung file
│   │   ├── jobs/           SQS, gộp job theo (repo, nhánh), retry và dead-letter
│   │   ├── worker/         vòng lặp worker, điều phối một lần quét
│   │   ├── analysis/       đường ống phân tích (xem bên dưới)
│   │   ├── store/          mô hình, generation, truy vấn recursive CTE
│   │   └── realtime/       SSE và Postgres LISTEN/NOTIFY
│   ├── migrations/     Alembic
│   └── tests/          unit, integration, tenant_isolation, incremental_vs_full, fixtures
├── frontend/           React + Vite + TypeScript, chia theo tính năng
├── infra/              hạ tầng AWS và mẫu key policy cho khóa KMS của khách
├── spike/              hai tuần spike (tree-sitter, GitHub App + KMS)
├── scripts/            dev, ci, git-hooks
├── docs/               design, adr, security, benchmarks
└── .github/workflows/
```

Đường ống `analysis/` đi theo thứ tự: `discover` (lọc file, giải nén an toàn, giới hạn) → `parsing/python` (node, biến, lời gọi, import) → `resolve` (resolve lời gọi, gắn mức tin cậy) → `incremental` (so SHA, resolve lại refs) → `graph_buffer` (ghi generation mới).

## Quy ước

- Mọi truy vấn dữ liệu đi qua `tenancy/`, không truy vấn trực tiếp từ router.
- Không lưu nội dung code, chỉ lưu con trỏ file, dòng, SHA. Tên biến lưu dạng mã hóa.
- Không ghi code, token hay tên ký hiệu vào log.
- Bí mật chỉ nằm trong Secrets Manager. `.env.example` chỉ liệt kê tên biến.
