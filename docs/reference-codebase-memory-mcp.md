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
- **Node trung gian cho lời gọi qua giao thức** (node Route và cạnh `HTTP_CALLS`/`HANDLES` trong `pass_route_nodes.c`): nơi gọi và hàm xử lý cùng trỏ vào một node theo tên, không đoán server nào nhận. Dự án này tự cài đặt lại cho tool MCP: node `tool:<tên>`, cạnh `TOOL_CALLS` và `DISPATCHES` (chiều theo luồng gọi để đồ thị gọi và impact đi xuyên qua), xem `analysis/parsing/python/mcp.py` và `analysis/graph.py`. Họ chưa hỗ trợ MCP.
- **Đường gọi giữa hai symbol** (`trace_path`: callers, callees, độ sâu giới hạn, mặc định bỏ test): `store/queries/trace.py` trả các đường gọi ngắn nhất giữa hai node. Thuật toán (hai lần duyệt theo khoảng cách rồi lọc cạnh nằm trên đường ngắn nhất) là tự thiết kế trên recursive CTE của PostgreSQL.
- **Liên kết test với code** (cạnh `TESTS`, `TESTS_FILE`; `detect_changes` với `scope: "tests"`): `store/queries/tests_for.py`. Dự án này không lưu cạnh riêng mà tính từ cạnh gọi đã có, và nhận diện bài test theo quy ước pytest.
- **Nói rõ kết quả rỗng không phải bằng chứng** (`check_index_coverage`: "clean result means no recorded gap, not proof of completeness"): trường `limitations` của `tests_for` và docstring các truy vấn.
- **Ánh xạ thay đổi sang symbol bị ảnh hưởng** (`detect_changes`: từ git diff tới symbol, vùng ảnh hưởng và test, kèm phân loại rủi ro): `store/queries/changes.py`. Dự án này nhận danh sách (file, khoảng dòng) từ người gọi thay vì tự chạy git, và không phân loại rủi ro.
- **Ứng viên code chết** (hàm không có caller, trừ điểm vào; lời khuyên kiểm tra dispatch động và quy ước framework trước khi xóa): `store/queries/dead_code.py`, trả kèm `limitations`.
- **Tổng quan kiến trúc** (`get_architecture`: hotspots, cycles): `store/queries/architecture.py`. Vòng import tìm bằng thuật toán Tarjan tự cài đặt. Chưa có phân cụm (Louvain).
- **Cạnh kế thừa và tham chiếu hàm** (`INHERITS`; `CALL_REFERENCE` cho callable dùng ở vị trí giá trị): cạnh `INHERITS` và `REFERENCES` trong `analysis/graph.py`.
- **Mọi lần nhắc tới không phải lời gọi là một lần dùng** (commit `3b2f1f1`, `internal/cbm/extract_usages.c` và `src/pipeline/pass_usages.c`: cạnh `USAGE` cho mọi identifier tham chiếu symbol của repo, trừ đúng tên đang được gọi; bậc dùng để lọc dead code đếm `CALLS`, `USAGE`, `CALL_REFERENCE`, `INHERITS`, `IMPLEMENTS` trong `src/store/store.c`): `REFERENCES` của Python (`parsing/python/extractor.py::_is_value_name`) và TS/JS (`parsing/typescript/extractor.py::_reference`) bỏ danh sách vị trí cố định (đối số, `return`, thuộc tính JSX) để nhận mọi vị trí giá trị. Khác họ: không có loại cạnh `USAGE` riêng mà dùng lại `REFERENCES`; chỉ nhận tên tìm được qua phạm vi, import hoặc `self`/`this`, không dùng tầng LSP; chỉ tạo cạnh tới hàm và method, không tới class hay biến. Java chưa đổi.
- **Mọi hàm trong file hoặc thư mục test là code test** (`extract_defs.c`: `def.is_test = def.is_test || is_test_file`; thư mục `/tests/`, `/test/`, `/spec/`, `__tests__/` trong `helpers.c`): `store/queries/dead_code.py::is_test_support` bỏ code hỗ trợ test khỏi ứng viên code chết. Dự án này áp quy tắc lúc truy vấn, không đổi cột `is_test`, và chưa tính thư mục `spec/`.
- **TypeScript/JavaScript** (commit `d5e39e5`): bảng đuôi file (`src/discover/language.c`) ->
  `parsing/typescript/__init__.py`; thứ tự thử đuôi, `index` và đọc `paths`/`baseUrl` theo
  tsconfig gần nhất (`path_alias.h`, `pass_pkgmap.c`) -> `resolve/ts_modules.py`; nhận file
  `.test/.spec` và `describe/it/test` (`pass_tests.c`) -> `parsing/typescript/tests.py`,
  `test_detection.is_ts_test_file`; đặt tên arrow function theo `variable_declarator`
  (`extract_defs.c`) -> `parsing/typescript/extractor.py`. Node test ảo, hook và cạnh
  `USES_FIXTURE`, cách tính binding theo frame là của dự án này. Không áp dụng tầng suy kiểu
  kiểu tsserver (`lsp/ts_lsp.c`).
- **Tài liệu bảo mật và quy trình CI riêng** (`SECURITY.md`, `scripts/ci`): `docs/security/`, `scripts/ci/`.

## Chưa áp dụng, nằm trong lộ trình

Node `Route` cho HTTP, `EnvVar`, `compare_graphs`, tìm kiếm full-text, cập nhật gia tăng (cần generation), bề mặt MCP cho agent.

## Không áp dụng

Phần đóng gói nhiều hệ điều hành, tích hợp 45 client agent, daemon cục bộ và hơn 160 grammar không thuộc phạm vi MVP.
