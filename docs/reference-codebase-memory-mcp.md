# Tham khảo: codebase-memory-mcp

Repo: https://github.com/DeusData/codebase-memory-mcp (MIT).

## Hai dự án khác nhau ở đâu

| | codebase-memory-mcp | Codebase Explorer |
|---|---|---|
| Hình thức | Công cụ chạy trên máy người dùng, giao tiếp qua MCP | Dịch vụ web nhiều công ty |
| Ngôn ngữ cài đặt | C thuần, không runtime | Python 3.12 (FastAPI), React |
| Lưu trữ | Đồ thị cục bộ trên máy | PostgreSQL, lọc theo tenant_id |
| Người dùng | Coding agent và một developer | Developer của công ty thuê, admin quản lý |
| Ngôn ngữ phân tích | 162 ngôn ngữ | Chỉ Python trong MVP |
| Bảo mật | Mọi thứ chạy cục bộ | Tài khoản, quyền theo repo, KMS BYOK, nhật ký truy cập |

## Điều học được và áp dụng ở đâu

- **Đường ống tách giai đoạn** (`discover`, `pipeline`, `graph_buffer`, `store`, `watcher`): giữ ranh giới tương tự trong `backend/src/explorer/analysis/` và `store/`.
- **Discover có chính sách lọc và giới hạn riêng** (gitignore, giới hạn tài nguyên khi lập chỉ mục, file `INDEX_RESOURCE_LIMITS.md`): `analysis/discover/` và `docs/security/`.
- **Bộ đệm đồ thị rồi mới ghi vào kho** (`graph_buffer`): tương ứng `graph_buffer/writer.py` ghi một generation mới rồi chuyển con trỏ.
- **Phân tích tác động và so sánh bản chụp** (`store_impact`, impact trong UI): `store/queries/impact.py`.
- **UI chia theo tính năng** (`graph-ui/src`: graph, impact, reader, search, ...): `frontend/src/features/`.
- **Có thư mục `spike/`, `docs/BENCHMARK.md`, `tests/fixtures`, `tests/fuzz`**: dùng cho spike hai tuần, đo độ chính xác cạnh và biến, và kiểm thử so sánh cập nhật gia tăng với quét đầy đủ.
- **Tài liệu bảo mật và quy trình CI riêng** (`SECURITY.md`, `scripts/ci`): `docs/security/`, `scripts/ci/`.

## Không áp dụng

Phần đóng gói nhiều hệ điều hành, tích hợp 45 client agent, daemon cục bộ và hơn 160 grammar không thuộc phạm vi MVP.
