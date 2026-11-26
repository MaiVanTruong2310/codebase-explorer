# Java (Phase 1): số đo trên tập tinh chỉnh

Pipeline `explorer.analysis` với `pipeline_version` 4. Ngày đo: 2026-11-26, máy phát triển
Windows, PostgreSQL 16 trong Docker.

**Đây là tập tinh chỉnh, không phải tập kiểm tra.** Resolver đã được sửa sau khi xem kết quả
trên chính repo này (chọn overload theo kiểu đối số, kiểu của biến nguyên thủy, lời gọi trong
class ẩn danh). Các số dưới đây vì vậy không nói gì về độ chính xác trên code chưa xem. Tập
kiểm tra Java phải được chọn và đóng băng trước khi chấm (plan đa ngôn ngữ, mục D7).

## spring-petclinic

Commit `500158f` (2026-09-29), 50 file `.java`.

| | Số |
|---|---|
| Node | 23 thư mục, 50 file, 50 type, 195 method/constructor |
| Bài test (`@Test`...) | 81 |
| Lời gọi | 1.705: resolved 358, ambiguous 0, unresolved 23, external 1.324 |
| Cạnh | CALLS 292 (high 85, medium 207), IMPORTS 24, INHERITS 8, REFERENCES 2, OVERRIDES 0 |
| Thời gian phân tích | 0,1 s |

Lời gọi theo `via`: annotation 736, import 665, star_import 143, scope 45, self 44, builtin
20, inherited_external 16, assigned 13.

Cần biết:

- **23 lời gọi unresolved đều là `unknown_receiver`**: receiver là tham số lambda hoặc kiểu
  generic `T`. Resolver Java không đoán theo tên, nên các lời gọi này không thành cạnh.
- **External chiếm 78% lời gọi.** Petclinic gọi Spring, JPA, MockMvc và JDK rất nhiều.
  Repository là interface của Spring Data (`extends JpaRepository`), nên `findById`, `save`...
  là external (`inherited_external`) dù được gọi qua type trong repo.
- **Không có cạnh OVERRIDES.** Repo không có cặp interface và class implement nào trong repo.
  Cạnh này mới được kiểm bằng test tự viết (`tests/integration/test_java_queries.py`).
- **Cạnh medium nhiều hơn high**, vì lời gọi qua field, tham số và biến có kiểu khai báo
  (`via=annotation`) đang để mức medium (quyết định D4: chỉ nâng mức khi có số đo trên tập
  kiểm tra).
- Kiểm tra thủ công: Claude xem 15 lời gọi resolved chọn ngẫu nhiên và mở code đối chiếu;
  cả 15 trỏ đúng method. **Đây là tự chấm trên tập tinh chỉnh**, cỡ mẫu nhỏ, không phải chuẩn
  độc lập. Chưa đo recall.

## Truy vấn với `follow_overrides` (Django)

Đo xem nhánh SQL đi ngược cạnh OVERRIDES tốn thêm bao nhiêu trên một repo lớn, dù repo đó
không có cạnh OVERRIDES nào. Repo: django `a2a0b4f`, node có nhiều cạnh CALLS tới nhất
(`SimpleTestCase.assertRaisesMessage`), mỗi truy vấn chạy 3 lần.

| Truy vấn | follow_overrides=false | follow_overrides=true |
|---|---|---|
| impact (medium, 5 bước) | 0,14–0,17 s | 0,20–0,25 s |
| tests_for (medium, 5 bước) | 0,17–0,19 s | 0,31–0,34 s |
| trace (low, 10 bước) | 0,03–0,05 s | 0,08–0,09 s |

Kết quả của hai chế độ giống nhau (không có cạnh OVERRIDES): 1.981 node bị ảnh hưởng, 1.942
bài test, trace dài 1 bước. Mặc định là bật, nên repo Python trả giá khoảng gấp đôi thời gian
cho các truy vấn này.

Sau lần đo này, `walk` bỏ nhánh đi ngược khi `repos.stats` của lần quét gần nhất cho biết repo
không có cạnh OVERRIDES (`_has_edges` trong `store/queries/_walk.py`). Repo không có cạnh này
vì vậy chạy cùng câu SQL như khi tắt `follow_overrides`. Chưa đo lại sau thay đổi.

**Chưa giải thích được:** lần quét Django vào DB để đo mất 597 s, so với 28 s trong
`core-public-repos.md`. Phần phân tích (không ghi DB) vẫn mất khoảng 14 s, và đồ thị Django
giống hệt bản trước (golden diff bằng 0), nên phần chậm nằm ở bước ghi DB. Phase 1 không sửa
bước ghi. Chưa đo lại khi máy rảnh.

## Đồ thị Python không đổi

Golden diff trên django `a2a0b4f`: node, cạnh, ref giống hệt `pipeline_version` 3; chỉ khác
giá trị `pipeline_version`.
