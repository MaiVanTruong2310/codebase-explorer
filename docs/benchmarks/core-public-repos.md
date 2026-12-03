# Core trên repo công khai

Chạy pipeline của backend (`explorer.analysis`, `pipeline_version` 3) và các truy vấn đồ thị
trên 4 repo công khai ghim theo commit trong `spike/week1-treesitter/repos.manifest.json`.
Ngày đo: 2026-11-17, PostgreSQL 16 trong Docker, máy phát triển Windows.

**Đây là số đo quy mô và tốc độ, không phải độ chính xác.** Chưa có nhãn độc lập cho cạnh nào
trong các repo này, và chưa đo recall. Tỉ lệ `resolved` cao không có nghĩa là cạnh đúng.

## Quy mô và thời gian quét

| Repo | Commit | File .py | Node | Cạnh | Refs | Quét |
|---|---|---|---|---|---|---|
| requests | 611c616 | 37 | 831 | 1.463 | 4 | 0,6 s |
| flask | d086db8 | 83 | 1.691 | 2.425 | 284 | 0,8 s |
| fastapi | 7a0a3f0 | 1.219 | 8.521 | 13.999 | 44 | 5–8 s |
| django | a2a0b4f | 2.937 | 47.512 | 91.605 | 9.476 | 28 s |

Thời gian quét gồm phân tích và ghi vào DB, đo một lần mỗi repo (fastapi và django đo hai
lần). Một lần chạy khi máy đang bận cho số lớn hơn 3 đến 6 lần; số đó không được ghi ở đây.
Django có 1 file lỗi cú pháp (không kiểm tra là file nào).

## Kết quả resolve lời gọi

| Repo | Lời gọi | resolved | ambiguous | unresolved | external | CALLS high / medium / low |
|---|---|---|---|---|---|---|
| requests | 2.687 | 40,1% | 3,3% | 12,2% | 44,4% | 713 / 216 / 213 |
| flask | 3.961 | 39,2% | 10,5% | 9,5% | 40,8% | 672 / 501 / 298 |
| fastapi | 23.111 | 31,3% | 13,2% | 21,7% | 33,9% | 3.617 / 1.560 / 6.307 |
| django | 190.515 | 41,6% | 8,3% | 12,7% | 37,5% | 46.707 / 9.083 / 14.890 |

Số xấu cần biết:

- **fastapi có nhiều cạnh low (6.307) hơn cạnh high (3.617).** Thư mục ví dụ của nó lặp lại
  cùng tên hàm ở hàng trăm file, nên lời gọi theo tên có nhiều ứng viên.
- **`unknown_attribute` ở django là 13.657 lời gọi**, và `unknown_receiver` ở fastapi là 3.244.
- Lời gọi ambiguous quá 5 ứng viên không thành cạnh: django có 9.476 ref như vậy.

## Thời gian truy vấn (node nóng nhất của mỗi repo)

| Truy vấn | requests | flask | fastapi | django |
|---|---|---|---|---|
| architecture | 0,12 s | 0,09 s | 0,18 s | 1,3–1,4 s |
| dead_code | 0,02 s | 0,04 s | 0,16 s | 1,3–1,4 s |
| impact (medium, 5 bước) | 0,01 s | 0,06 s | 0,11 s | 0,10 s |
| tests_for | 0,01 s | 0,06 s | 0,06 s | 0,13–0,22 s |
| file_neighbors | 0,07 s | 0,07 s | 0,11 s | 0,42 s |
| changes (cả file) | 0,06 s | 0,07 s | 0,10 s | 0,62 s |
| trace (low, 10 bước) | 0,02 s | 0,02 s | 0,05 s | 0,04–0,06 s |

Trên cả 4 repo, khoảng cách `trace` trả về bằng khoảng cách `tests_for` báo cho cùng cặp node.

## Hai lỗi tìm ra nhờ phép đo này (đã sửa)

1. **`file_neighbors` chạy hơn 7 phút trên django** (bị dừng tay, chưa bao giờ chạy xong).
   Truy vấn join bảng `nodes` hai lần với điều kiện `OR`. Đã viết lại thành các truy vấn theo
   danh sách id dùng khóa chính và index theo target; thêm `ANALYZE` sau khi ghi đồ thị.
2. **Nhận diện test bỏ sót gần hết test kiểu unittest.** Django chỉ được đếm 1.185 bài test;
   45% hàm và method (14.788) bị liệt vào ứng viên code chết. Sau khi nhận diện class kế thừa
   `TestCase` và lưu `is_test` lúc quét:

   | django | Trước | Sau |
   |---|---|---|
   | Bài test | 1.185 | 17.982 |
   | Ứng viên code chết | 14.788 (45%) | 1.124 (3%) |
   | Test tới node nóng nhất | 98 | 1.942 |

   Ba repo còn lại (dùng pytest) không đổi: 347, 391 và 2.785 bài test.

## Giới hạn của phép đo

- Quy tắc nhận diện test unittest được sửa **sau khi nhìn kết quả trên django**. Vì vậy 4 repo
  này không còn là tập kiểm tra độc lập cho việc nhận diện test; muốn kiểm chứng cần repo khác.
- Số ứng viên code chết chưa được kiểm tra thủ công ở repo nào ngoài chính dự án này (ở đó cả
  6 ứng viên đều là báo sai). Không suy ra tỉ lệ đúng từ các con số trên.
- Vòng import: django có 17 vòng, vòng lớn nhất 168 file. Con số tính cả import đặt trong hàm
  để tránh vòng lúc nạp module, nên cao hơn số vòng gây lỗi thật.
- Chưa đo bộ nhớ, và chưa đo repo lớn hơn django.

## Thay đổi giữa hai lần quét (3c, pipeline 6)

Đo ngày 2026-11-29 trên django `a2a0b4f` (47.512 node, 91.605 cạnh), Postgres 16 trong Docker
trên máy dev Windows, DB test. Mỗi số đo một lần, máy đã chạy repo này trước đó (I/O ấm).

| Bước | Thời gian |
|---|---|
| `analyze` (gồm hash) | 26,1–27,8 s |
| Riêng hash thân node (46.829 node có hash) | 0,69–0,75 s |
| `snapshot`: đọc node cũ trước khi ghi đè | 0,97 s |
| `diff` | 0,11 s (329 dòng) |
| `record_changes`: xoá và ghi `scan_changes` | 0,20 s |
| `scan_updates` (truy vấn API, `limit=2000`) | 27–46 ms |
| `write_graph` (để so, không đổi so với main) | 22,6–27,2 s (main: 21,8–25,7 s) |

Phần 3c thêm khoảng 2 s vào một lần quét lại, chủ yếu là đọc lại node cũ và tính hash. Lần
`diff` này dùng bản mới giả lập (đổi hash của 1% hàm và method), không phải một commit thật.

**Vấn đề có từ trước, chưa xử lý:** gọi `scan_repo` trên django vào DB test không xong trong
280 s, với cả code của `main` lẫn nhánh này, trong khi `analyze` + `write_graph` gọi trực tiếp
chỉ mất khoảng 50 s. Lúc treo, server Postgres chạy 100% CPU ở câu `INSERT INTO edges`. Chưa
tìm ra nguyên nhân; bảng trên ghi lại số đo không qua `scan_repo`.

## TypeScript/JavaScript: ghi DB trên date-fns (giai đoạn 3, 2026-12-01)

`scan_repo` (phân tích, chụp đồ thị cũ, `write_graph`, `record_changes`) vào DB test, PostgreSQL
16 trong Docker, máy phát triển Windows, `pipeline_version` 9. Repo date-fns ở commit
`a9739fb` (tập kiểm tra TS/JS), 1.778 file, đo bằng script ngoài repo gọi thẳng `scan_repo`.

| Lần | Thời gian | Node | Cạnh |
|---|---|---|---|
| Quét lần đầu (DB trống) | 13,4 s | 4.615 | 8.850 |
| Quét lại (ghi đè, có `scan_changes`) | 10,1 s | 4.615 | 8.850 |

Riêng `analyze` trên cùng repo mất 4,4 s (lần chạy thứ hai). Đo một lần mỗi dòng. Không có
truy vấn mới trong giai đoạn 3, nên không đo lại truy vấn.

## REFERENCES ở mọi vị trí giá trị và dead code (pipeline 10, 2026-12-03)

So code ở `8d195e2` (pipeline 9) với bản sửa (pipeline 10) trên cùng mã nguồn, máy phát triển
Windows. Chỉ đo `analyze` (không ghi DB), hai lần liên tiếp mỗi bản. Ứng viên dead code tính
trong bộ nhớ bằng một script ngoài repo áp đúng quy tắc của `dead_code.py` từng bản; với
codebase-explorer, bản 9 ra đúng 91 ứng viên như truy vấn thật trên DB.

| Repo | Bản | `analyze` (s) | Cạnh | REFERENCES | Ứng viên dead code |
|---|---|---|---|---|---|
| codebase-explorer `8d195e2` (file đã track) | 9 | 17,67 / 3,48 | 8.639 | 142 | 91 |
| | 10 | 3,81 / 3,83 | 8.697 | 200 | 24 |
| django `a2a0b4f` | 9 | 26,38 / 27,28 | 92.043 | 2.586 | 1.213 |
| | 10 | 26,76 / 28,33 | 94.089 | 4.632 | 275 |

- Ứng viên bị loại: codebase-explorer 67 (36 do bỏ code hỗ trợ test, 31 do REFERENCES mới
  hoặc method vòng đời React); django 938 (745 do code hỗ trợ test, 193 do REFERENCES mới).
  Không có ứng viên mới xuất hiện ở cả hai repo.
- Thời gian `analyze` tăng trong khoảng nhiễu đo (lần 2: +0,35 s và +1,05 s). Chưa đo thời
  gian ghi DB và chưa đo lại các truy vấn.
- Chưa kiểm tra từng ứng viên bị loại trên django có thật sự được dùng hay không; số giảm
  không có nghĩa là chính xác hơn. Không đo trên tập kiểm tra TS/JS và Java đã đóng băng.
