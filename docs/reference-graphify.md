# Tham khảo: Graphify

Dịch vụ: https://graphify.com (bản hosted, mã nguồn đóng). Repo này được index trên Graphify
và truy vấn qua MCP.

Tài liệu này chủ yếu ghi **hành vi quan sát được qua các tool MCP** của bản hosted. Riêng
khi thiết kế TS/JS (30/11/2026), bản mã nguồn mở (https://github.com/Graphify-Labs/graphify,
Apache-2.0, commit `5d962d2`) được đọc ngoài repo để học ý tưởng; xem mục "Nguồn tham khảo"
trong `docs/design/typescript-javascript-plan.md`. Không có mã nào được sao chép; mọi cài đặt
trong dự án là tự viết.

## Hai dự án khác nhau ở đâu

| | Graphify (hosted) | Codebase Explorer |
|---|---|---|
| Hình thức | Dịch vụ index repo GitHub, trả lời agent qua MCP | Dịch vụ web nhiều công ty, giao diện cho developer |
| Tìm kiếm | Có tìm theo ngữ nghĩa (embedding) và hỏi bằng câu | Chỉ tìm theo tên |
| Nội dung code | Trả thân hàm trong kết quả | Không lưu code; đọc từ thư mục nguồn khi cần |
| Mức tin cậy cạnh | `conf` số và `resolution` (typed, reference...) | `confidence` high/medium/low theo cách resolve |

## Điều học được và áp dụng ở đâu

- **Test liên kết với một symbol** (`graphify_tests_for`: kết quả ghi rõ test gọi trực tiếp
  hay qua một hàm trung gian, kèm số bước): `store/queries/tests_for.py`. Dự án này đi ngược
  cạnh gọi tới `depth` bước, trả `distance` và mức tin cậy của đường đi, và nhận diện bài
  test bằng quy ước pytest (`is_test_case` trong `store/queries/rows.py`).
- **Impact kèm thông tin test** (`graphify_impact` với `include_risk=true` xếp hạng file nóng
  theo việc có test liên kết hay không): `store/queries/impact.py` thêm `affected_tests_total`
  và `affected_entries`. Dự án này **không** chấm điểm rủi ro, chỉ báo số đếm, vì ngưỡng
  "rủi ro cao" là con số tự đặt.
- **Phụ thuộc ở cấp file** (`graphify_file_neighbors`: file import gì, bị ai import):
  `store/queries/file_neighbors.py`. Dự án này gộp thêm cạnh gọi và đường qua node MCP, vì
  cạnh IMPORTS trỏ tới `__init__.py` khi tên được re-export.
- **Đường gọi giữa hai symbol** (`graphify_trace`: trả tối đa `k_paths` đường, phân biệt cạnh
  đã resolve và cạnh suy đoán): `store/queries/trace.py`, với `min_confidence` đóng vai trò
  tương tự `strict_calls`.
- **Mọi kết quả ghi commit và thời điểm index** (`commitSha`, `freshness`): mỗi lần quét
  lưu `commit_sha` và `pipeline_version` vào repo (`analysis/discover/git_head.py`,
  `worker/scan_orchestrator.py`), trả về qua `GET /repos/{id}`. Chưa gắn vào từng kết quả
  truy vấn.
- **Số liệu tổng của đồ thị** (`graph_stats`): `store/queries/architecture.py`.
- **Nói rõ giới hạn trong kết quả** (ví dụ "không phải độ phủ khi chạy", "không phải kết luận
  kiểm chứng"): trường `limitations` của `tests_for`, và docstring của các truy vấn.
- **TypeScript/JavaScript** (bản mã nguồn mở, commit `5d962d2`): parse `.tsx` bằng grammar
  TSX để không mất lời gọi trong JSX -> `parsing/typescript/__init__.py`; coi `<Comp />` như
  lời gọi -> cạnh CALLS `via = "jsx"`; nối symbol qua re-export -> `TsIndex.export_target` trong
  `resolve/ts_resolver.py`; viết lại `export type * from` -> `extractor.preprocess`. Không áp
  dụng điểm tin cậy dạng số và bước dùng model.

## Không áp dụng (chưa)

- Tìm theo ngữ nghĩa và hỏi bằng câu: cần mô hình embedding và mâu thuẫn với quy ước không
  lưu nội dung code; phải quyết định phạm vi embed trước.
- Cụm (community) và xếp hạng file theo câu hỏi.
- Review PR tự động.
