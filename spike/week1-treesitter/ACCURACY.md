# Chấm độ chính xác cạnh gọi hàm (làm sau)

Phần này đã được tách khỏi spike đo tốc độ ([README.md](README.md)) và **chưa thuộc core**. Khi nào cần đánh giá chất lượng resolve thì quay lại đây.

## Chạy

Dùng Python trong `backend/.venv`, chạy từ `spike/week1-treesitter/`. Trên Linux, thay `..\..\backend\.venv\Scripts\python` bằng `../../backend/.venv/bin/python`.

```
..\..\backend\.venv\Scripts\python accuracy.py sample                      # 50 lời gọi mỗi repo, seed 1234
..\..\backend\.venv\Scripts\python accuracy.py sample --repo flask -n 100 --seed 7 --stratify
..\..\backend\.venv\Scripts\python accuracy.py score                       # đọc results/*-labels.csv
```

Tùy chọn chung (đặt trước tên lệnh): `--repos-dir`, `--results-dir`. `sample` dùng chung cách chọn repo với `measure.py run` (`--repo`, `--repo-path`).

`results/<repo>-labels.csv` là dữ liệu cục bộ, không chia sẻ: cột `call_text` chứa một dòng lời gọi (tối đa 160 ký tự) để người gán nhãn đọc được.

## Gán nhãn thủ công

`sample` tạo `results/<repo>-labels.csv` với các cột `file, line, caller, call_text, prediction, kind, via, label`. Lệnh này không ghi đè CSV đã có (dùng `--force` nếu muốn). `--stratify` chia đều n cho 4 loại, giúp có đủ mẫu `resolved`/`ambiguous` để đo. Nên tập trung vào nhóm `via=name`, vì đây là nguồn sai chính.

Điền cột `label` bằng một trong:
- `ok`: dự đoán đúng.
  - `resolved`: đúng hàm được gọi.
  - `ambiguous`: hàm thật có trong danh sách ứng viên.
  - `external`: thật sự là thư viện ngoài hoặc builtin.
  - `unresolved_internal`: thật sự không có định nghĩa tĩnh nào trong repo khớp.
- `wrong`: dự đoán sai.
- `skip`: không xác định được.
- `dynamic`: lời gọi qua tham số hoặc callback (`fn()`, `callback(x)`, tham số có giá trị mặc định là một hàm), bất kể chỗ gọi truyền vào lambda, hàm trong repo hay object ngoài. Phân tích tĩnh theo tên không thể chấm đúng/sai những lời gọi này, nên chúng được đếm riêng, không tính vào độ chính xác. Đây cũng là một phần cạnh mà công cụ có thể bỏ sót (ví dụ `with_retry(_call)` khiến cạnh tới `_call` không xuất hiện).

`score` in độ chính xác `ok / (ok + wrong)` theo từng loại, theo từng `kind/via`, và tổng.

## Giới hạn của cách chấm

- Nhãn do người nhìn thấy dự đoán của tool gán thì không phải chuẩn độc lập. Nhãn do Claude gán phải ghi rõ.
- Tách tập tinh chỉnh (repo cá nhân) và tập kiểm tra (repo công khai chưa xem). Đóng băng phiên bản tool trước khi gán nhãn tập kiểm tra.
- `unresolved_internal` được tính `ok` dù thực chất có thể là gọi ra thư viện ngoài.
- `ambiguous` được tính đúng chỉ cần hàm thật nằm trong danh sách ứng viên.
- Chưa đo recall (cạnh bị bỏ sót).

## Tiêu chí đạt (gợi ý, cần chỉnh)

| Tiêu chí | Ngưỡng gợi ý |
|---|---|
| Độ chính xác `resolved` (từ nhãn thủ công, ≥ 50 mẫu mỗi repo) | ≥ 90% |
| Độ chính xác `ambiguous` (hàm thật có trong danh sách ứng viên) | ≥ 80% |
