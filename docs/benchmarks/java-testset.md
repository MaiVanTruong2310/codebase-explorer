# Tập kiểm tra Java (đã đóng băng)

Chốt ngày 2026-11-26 (plan đa ngôn ngữ, quyết định D7). Repo do Gemini đề cử chỉ dựa trên
metadata (trang GitHub, README, `pom.xml`); chưa ai trong dự án mở mã nguồn của các repo này.

## Repo và commit

| Nhóm | Repo | Commit | File .java | Lombok |
|---|---|---|---|---|
| Thư viện nhiều overload | [google/gson](https://github.com/google/gson) | `d9b5079eaa4567219771bba6d04289cf45c7589b` | 268 | Không |
| Thư viện nhiều static utility | [apache/commons-lang](https://github.com/apache/commons-lang) | `dfc6c4c946c9101851b5050a89e49222ac24dfa3` | 647 | Không |
| Ứng dụng Spring Boot nhiều module | [apolloconfig/apollo](https://github.com/apolloconfig/apollo) | `69a2b1fc0ef43744f9357b07ad1912c54981b38c` | 776 | Không |
| Ứng dụng Spring Boot có Lombok | [macrozheng/mall](https://github.com/macrozheng/mall) | `dcaa93b3150352e5044708d7211b5bed0af4509f` | 523 | Có |

Số file `.java` lấy từ danh sách cây Git của GitHub tại commit trên, không phải từ lần quét
của tool.

## Phiên bản tool được chấm

Commit `f7e39b6` (`feat(analysis): add Java support with OVERRIDES edges`), `pipeline_version`
4. Kết quả chấm trên tập này chỉ có giá trị cho phiên bản đó.

## Quy tắc

- Không sửa resolver hay extractor Java dựa trên kết quả chạy trên 4 repo này. Lỗi tìm ra ở
  đây được ghi lại; muốn sửa thì sửa trên tập tinh chỉnh (spring-petclinic, fixture tự viết),
  rồi chấm lại tập này với phiên bản mới và ghi rõ đó là lần chấm thứ hai.
- Mã nguồn tải về để chấm nằm ngoài repo, không đưa vào repo.
- Gán nhãn theo quy tắc chung của dự án (`CLAUDE.md`, mục "Đánh giá phải khách quan"): lời gọi
  qua tham số hoặc callback gán `dynamic`; mỗi nhãn phải có bằng chứng trong code; nếu Claude
  gán nhãn thì ghi rõ, vì đó không phải chuẩn độc lập.
- Báo cả số xấu, cỡ mẫu và giới hạn của cách chấm. Chưa đo recall thì nói rõ.

## Cách chấm (lần 1)

- Mẫu: 85 lời gọi mỗi repo, tổng 340, seed `20261126` (script ngoài repo,
  `java_sample.py`). Phần A: 40 lời gọi chọn đều trên mọi lời gọi, dùng ước lượng recall.
  Phần B: 30 resolved, 10 unresolved, 5 ambiguous theo kết quả của tool, dùng tính precision
  theo từng loại. Bỏ các lời gọi mà cùng dòng có hai lời gọi trùng tên.
- **Nhãn do Gemini (AI) gán**, không phải con người, và không phải chuẩn độc lập. Gemini gán
  mù: chỉ nhận vị trí lời gọi, không thấy dự đoán của tool (dự đoán để riêng trong thư mục
  Gemini được dặn không mở).
- Đích thật của một lời gọi Java là method mà javac chọn lúc biên dịch (theo kiểu khai báo của
  receiver). Gọi qua interface thì đích là method của interface. Quy tắc gán `dynamic` cho lời
  gọi qua tham số của Python không áp dụng cho Java, vì ở Java kiểu tĩnh xác định được đích.
- Lúc lấy mẫu, Claude thấy số đếm tổng của từng repo (số lời gọi resolved, external...),
  nhưng không xem lời gọi hay đoạn code cụ thể nào.
- Số file `.java` khi tải về: apollo 787 (775 sau khi bỏ thư mục build), mall 524. Bảng trên
  ghi số của GitHub (776 và 523); chênh lệch do cách đếm khác nhau, chưa kiểm chi tiết.

## Ghi chú về thứ tự làm

Plan yêu cầu đóng băng tập kiểm tra trước khi viết resolver. Thực tế resolver Java đã được viết
(commit `f7e39b6`) trước khi chốt tập này. Các repo trong tập chưa được mở trong lúc viết, nên
chúng vẫn là tập chưa xem; điểm lệch là thứ tự, không phải dữ liệu bị lộ.
