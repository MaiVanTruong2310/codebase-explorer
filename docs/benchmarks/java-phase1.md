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

## Sau khi giữ tham số generic (sau `f7e39b6`)

Vẫn trên spring-petclinic (tập tinh chỉnh). Lỗi tìm ra: 13 lời gọi bị tính external dù đích ở
trong repo, vì receiver là kết quả của lời gọi trên kiểu generic (`pets.get(0).getType()`,
`verify(owners).findByLastNameStartingWith(...)`). Sau khi giữ tham số generic và thêm bảng
kiểu trả về (`resolve/java_library.py`):

| | Trước | Sau |
|---|---|---|
| resolved | 358 | 365 |
| external | 1.324 | 1.317 |
| trong đó `via=external_chain` (không chắc) | (chưa tách) | 523 |
| CALLS high / medium | 85 / 207 | 85 / 210 |

6 lời gọi còn lại trùng tên method trong repo đều là `toString()` trên kiểu JDK (`LocalDate`,
`Path`), tức external thật. 523 lời gọi `external_chain` là ước lượng: phần lớn là chuỗi builder
(`mockMvc.perform(...).andExpect(...)`), nhưng không chứng minh được hết là external.

`external_root` giờ là kiểu của receiver (ví dụ `java.util.Optional`), không còn là gốc của cả
chuỗi gọi.

## Kiểm đầu cuối qua API (2026-11-27)

Quét vào Postgres qua `POST /api/repos`, rồi gọi mọi endpoint (`tree`, `node`, `graph`,
`impact` bật/tắt `follow_overrides`, `tests-for`, `trace`, `file-neighbors`, `code`, `changes`,
`search`, `architecture`, `dead-code`) trên node có nhiều cạnh CALLS tới nhất của mỗi ngôn ngữ.
Script nằm ngoài repo. Tất cả trả 200; không có cạnh nào nối file Python với file Java.

| Repo | Commit | File | Node | CALLS | OVERRIDES | Bài test | Quét + ghi DB |
|---|---|---|---|---|---|---|---|
| jsoup (Java) | `d90d575` | 216 java | 5.433 | 16.029 | 406 | 2.083 | 5,1 s |
| py4j (Python + Java) | `da6bbb5` | 149 java, 58 py | 2.788 | 3.517 | 129 | 507 | 2,4 s |
| spring-petclinic (Java) | `500158f` | 50 java | 318 | 295 | 0 | 81 | 1,3 s |
| backend của dự án (Python) | `ca8a812` | 127 py | 723 | 918 | 0 | 161 | — |

Mỗi endpoint mất dưới 0,4 s trên các repo này.

Tìm ra và đã sửa trong lần kiểm này:

- `POST /changes` chưa đi qua cạnh OVERRIDES, nên cho ít node bị ảnh hưởng hơn `impact` của
  cùng node (py4j `Gateway.getObject`: 115 so với 146). Đã thêm `follow_overrides` (mặc định
  bật) vào `changes`; giờ hai truy vấn cho cùng kết quả.
- Annotation test tự định nghĩa (composed annotation của JUnit 5, ví dụ `@MultiLocaleTest` của
  jsoup được gắn `@ParameterizedTest`) không được nhận là test. Đã nhận ra cả khi lồng nhiều
  lớp; jsoup tăng từ 2.071 lên 2.083 bài test.

Repo trộn Python và Java (py4j) — hai ngôn ngữ tương tác thế nào trong đồ thị:

- Mỗi ngôn ngữ có đồ thị riêng trong cùng repo: cây thư mục, architecture, dead_code tính
  chung; lời gọi, kế thừa, import chỉ nối trong cùng ngôn ngữ.
- Python gọi Java qua gateway của py4j (đối tượng proxy, tên method dựng lúc chạy), nên **không
  có cạnh nào từ Python sang Java**. `impact` của một method Java không thấy nơi gọi phía
  Python.
- Hệ quả rõ nhất ở `dead_code`: 198 method Java bị liệt kê, trong đó 92 có tên xuất hiện trong
  file `.py` (dấu hiệu được gọi từ Python, không phải bằng chứng; tên như `run`, `shutdown` rất
  phổ biến). Giới hạn này đã ghi vào `DEAD_CODE_LIMITATIONS`.

Chưa sửa:

- Annotation trên bài test (`@MultiLocaleTest`, `@Execution`) vẫn được đếm là điểm vào trong
  `architecture.entries` và `impact.affected_entries`.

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
