# So sánh commit: xem commit hoặc push đổi gì, ai bị ảnh hưởng

Trạng thái: **đã làm giai đoạn 1 và 2** (lõi so sánh, dòng lệnh, hai API, tab "Lịch sử commit" trong
trang repo). Chưa làm: tiện ích VS Code, bảng bộ đệm trong DB, webhook. Ý tưởng "đồ thị thay đổi theo commit" lấy cảm
hứng từ Source Control Graph của VS Code và từ phần phân tích tác động của Graphify
(`docs/reference-graphify.md`); phần cài đặt tự viết theo mô hình dữ liệu của dự án này.

## Bài toán

Hai nhu cầu, cùng một phép tính:

1. **Xem trước khi push**: những commit sắp đẩy lên làm đổi hàm nào, nơi nào gọi tới chúng, bài
   test nào chạm tới.
2. **Xem lại lịch sử**: thành viên nhóm chọn hai commit (hoặc một khoảng) để nắm đã có gì thay
   đổi và ảnh hưởng đến đâu, không cần đọc từng diff.

Phép tính chung: `compare(base, head)` → node thêm/sửa/xoá → những nơi gọi tới node đã sửa (đi
ngược theo cạnh gọi, như `impact`) → trong đó bài test nào.

## Quyết định

- **So hai đồ thị trong bộ nhớ, không ghi DB.** ID node không chứa số dòng
  (`app/core.py::Engine.run`) nên đồ thị của hai commit so được với nhau. `analysis/compare.py`
  là hàm thuần (so node theo hash thân hàm, đi ngược cạnh gọi bằng cùng `CALL_KINDS` với
  `impact`). Không đụng vào đồ thị "hiện tại" của repo (`graph_buffer`), nên không có rủi ro làm
  hỏng dữ liệu đang xem.
- **Máy chủ chỉ so repo GitHub**, bằng tarball tại đúng SHA (`github/tarball.py`, đã có kiểm
  kích thước, giải nén an toàn, token installation cho repo private). Máy chủ không chạy `git`
  trong thư mục của người dùng (`analysis/discover/git_head.py` cố ý đọc `.git` trực tiếp).
- **Repo cục bộ dùng dòng lệnh trên máy của chính người dùng**:
  `python -m explorer.worker.commit_compare <thư mục> <base> <head>` hoặc `--push` (so HEAD với
  `@{u}`). Dòng lệnh dùng `git archive`, không cần DB, không gửi gì đi đâu.
- **Không lưu và không trả mã nguồn.** Thư mục tạm bị xoá ngay sau khi phân tích. Kết quả chỉ có
  id node, tên, đường dẫn tương đối, số dòng, khoảng cách.
- **Gói**: dùng tính năng `impact` (Pro trở lên) và `max_files`, `max_depth` của gói.

## API (giai đoạn 1)

| Endpoint | Việc |
|---|---|
| `GET /api/repos/{id}/commits?ref=&limit=` | Commit gần đây của nhánh (mã, dòng đầu thông điệp, tên tác giả, thời điểm). Không lấy email. |
| `GET /api/repos/{id}/compare?base=&head=&depth=` | Node đổi và node bị ảnh hưởng giữa hai commit. `base`, `head` là SHA đầy đủ, nhánh hoặc tag (nhánh, tag được đổi ra SHA trước). |

`compare` quét hai commit trong request (cỡ chục giây tới vài chục giây với repo vài trăm file),
nên có ba biện pháp giảm rủi ro: tối đa 2 lượt chạy đồng thời mỗi tiến trình (quá thì 429); kết
quả giữ trong bộ nhớ theo `(tenant, repo, base, head, depth, max_files)`, tối đa 64 mục
(`cached: true` khi trúng); `GET /commits` chỉ gọi GitHub API.

## Giới hạn đã biết (trả kèm trong `limitations`)

- Ước lượng tĩnh: đổi tên là xoá + thêm; sửa docstring tính là sửa; lời gọi động không thấy.
- Bài test gọi qua HTTP (không gọi hàm trực tiếp) không hiện ở "bài test bị ảnh hưởng". Khi chạy
  thử trên commit thật của repo này, số bài test bị ảnh hưởng là 0 vì lý do đó.
- Thay đổi chỉ ở cấp module (import, hằng số) chỉ được đếm, không lan truyền.
- Quét thật hai commit nên chậm; chưa có hàng đợi việc nền (`jobs/` còn rỗng).

## Các giai đoạn tiếp

1. **Đã làm**: lõi, dòng lệnh, `/commits`, `/compare`, test.
2. **Đã làm — giao diện web** (`frontend/src/features/history/HistoryView.tsx`): tab trang "Lịch sử" trong repo: danh sách commit, chọn hai commit, hiện node đổi
   và nơi bị ảnh hưởng, bấm vào node mở đồ thị tác động sẵn có. Cần `frontend/src/api/types.ts`
   khớp `api/compare_schemas.py`.
3. **Bộ đệm bền**: bảng `commit_compares` khoá `(tenant_id, repo_id, base_sha, head_sha,
   pipeline_version)` chỉ lưu dữ liệu cấu trúc, để khỏi quét lại sau khi khởi động lại và để
   chia sẻ giữa các thành viên. Thêm migration số tiếp theo; tăng `PIPELINE_VERSION` thì bỏ cache.
4. **Chạy nền**: đưa `compare` vào hàng đợi việc, trả `202` rồi để giao diện hỏi lại (cần `jobs/`).
5. **Trước khi push cho repo máy chủ**: tiện ích gửi lên *chỉ* đường dẫn file, khoảng dòng phía
   cũ và SHA gốc (không gửi mã). Máy chủ ánh xạ khoảng dòng lên đồ thị của đúng commit gốc
   (`analysis/compare.py::parse_unified_diff`, `nodes_in_ranges` đã có) rồi dùng truy vấn
   `impact` sẵn có. Hàm mới và cạnh gọi mới không thấy được; phải ghi rõ trong kết quả.
6. **Tiện ích VS Code / Antigravity**: gọi các API trên (hoặc dòng lệnh cho repo cục bộ), vẽ
   trong Source Control và webview. Làm sau cùng vì chỉ là lớp mỏng trên API.
7. **Webhook push**: tự quét commit mới và tính sẵn so sánh với commit trước; thay cho việc quét
   khi có người mở.

## Bảo mật

- Quyền xem theo repo như mọi API khác (`ScopeDep`); repo tenant khác trả 404.
- `base` và `head` qua `validate_ref` trước khi ghép vào URL GitHub; dòng lệnh chỉ nhận tham chiếu
  khớp regex, từ chối chuỗi bắt đầu bằng `-`.
- Token installation chỉ nằm trong bộ nhớ tiến trình, không ghi log, không trả ra ngoài.
- Lỗi GitHub trả 502 kèm thông điệp đã được lọc, không kèm URL (có thể chứa token).
