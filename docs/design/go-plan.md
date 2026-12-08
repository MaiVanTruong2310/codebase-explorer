# Go (plan)

Trạng thái: **G0–G10 đã duyệt theo đề xuất (08/12/2026)**. Giai đoạn 0, 1, 2 xong (xem "Kết
quả giai đoạn 1" và "Kết quả giai đoạn 2"). Tập kiểm tra đã chọn và chấm lần 1 ở
`docs/benchmarks/go-testset.md`: theo yêu cầu của người dùng, Claude chọn repo bằng quy tắc trên
metadata thay cho nguồn độc lập, và Claude gán nhãn. Đã đo thời gian trên terraform, chưa đo bộ
nhớ.
Ngày viết: 08/12/2026.

Mục tiêu: thêm họ ngôn ngữ `go`. Họ này nhận `.go`, cài `Language` trong
`analysis/languages/base.py` như `python.py`, `java.py`, `typescript.py`, `csharp.py`, rồi ghi
vào `GraphBuilder` chung. Các truy vấn trong `store/queries/` giữ nguyên, vì chúng chỉ đọc
node, cạnh và `nodes.is_test`.

## Vì sao chọn Go (G0)

| Ứng viên | Lợi | Hại |
|---|---|---|
| **Go** (đề xuất) | Phổ biến cho backend, CLI và hạ tầng (Kubernetes, Docker, Terraform). Import là đường dẫn package có trong `go.mod`, nên phân biệt nội bộ/ngoài repo rất chắc. Không có overload hay kế thừa, nên resolver đơn giản hơn Java và C#. Grammar `tree-sitter-go` 0.25.0 có trên PyPI. | Interface thoả mãn ngầm (không có `implements`), struct embedding, build tag (`//go:build`, `_linux.go`), nhiều giá trị trả về. |
| Kotlin | Dùng lại được nhiều phần của `java_resolver.py`. | Repo Kotlin thường trộn với Java, mà lời gọi hiện chỉ resolve trong cùng họ ngôn ngữ, nên lời gọi Kotlin → Java sẽ mất nếu chưa làm resolve liên họ. Grammar 1.1.0 là bản cộng đồng. |
| PHP | Nhiều ứng dụng web (Laravel, WordPress). | Kiểu động như Python; autoload PSR-4 qua `composer.json`; `.php` trộn HTML. |
| Rust | Kiểu tĩnh, module rõ ràng. | Trait, macro và suy kiểu khó; người dùng Rust ít cần công cụ loại này hơn. |

Go cho lợi ích lớn nhất với công ít nhất, và mở rộng sang một nhóm người dùng mới (hạ tầng,
DevOps). Kotlin hợp làm ngôn ngữ sau Go, cùng lúc với resolve liên họ Java ↔ Kotlin.

Đề xuất làm Go **sau khi** PR `fix/csharp-audit1` được merge. Go dùng resolver riêng
(`go_resolver.py`) và không sửa `java_resolver.py`, nên hai nhánh ít đụng nhau.

## Quyết định (đã duyệt theo đề xuất, 08/12/2026)

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| G1 | Grammar | `tree-sitter-go` (PyPI 0.25.0). Bước 0 kiểm tra ABI với `tree-sitter 0.26.0` đang dùng. |
| G2 | Package và module | Đọc `go.mod` (dòng `module`), cả nhiều `go.mod` trong một repo và `go.work`. Package = thư mục. Import path nằm dưới một module của repo thì là **nội bộ**; còn lại (thư viện chuẩn, thư viện ngoài) là external. Bỏ `replace` trỏ ra ngoài repo. Không đọc `vendor/`. |
| G3 | Node cho method | Method `func (s *Server) Run()` có ID `<file>::Server.Run` theo file chứa method. `parent_id` là node type nếu type nằm cùng file, nếu không thì là file (giống partial C#). Một `TypeInfo` gộp method từ mọi file của package. |
| G4 | Build tag và file theo hệ điều hành | Đọc mọi file, không đánh giá build tag. Khi một tên có nhiều định nghĩa trong cùng package (`f_linux.go`, `f_windows.go`), lời gọi được **cạnh tới mọi bản**, confidence medium, `via = "build_variant"`. Không coi đó là ambiguous. |
| G5 | Gọi qua interface | Tự tính **method set** để biết type nào thoả mãn interface (so tên method và số tham số; kiểu tham số chỉ so khi biết chắc). Lời gọi `x.M()` với `x` có kiểu interface: cạnh tới method của interface (high), cộng cạnh `DISPATCHES` tới bản cài đặt trong repo nếu có ≤ 5 bản; nhiều hơn thì ghi `refs`. |
| G6 | Struct embedding | Embedding (`type A struct { B }`) thành cạnh **INHERITS** A → B, và method của B được "đẩy lên" để resolve `a.M()`. Embedding interface trong interface cũng thành INHERITS. |
| G7 | IMPORTS | `import "mod/pkg"` nhập cả package, nên không tạo cạnh tới mọi file của package. Cạnh IMPORTS đi từ file tới file định nghĩa symbol được dùng thật (`pkg.F`, `pkg.T`), như C5 của C#. |
| G8 | Đoán theo tên khi không biết kiểu receiver | **Không đoán**, giống Java, TS và C# (`reason = "unknown_receiver"`). |
| G9 | Code sinh ra | File có dòng `// Code generated ... DO NOT EDIT.` vẫn được phân tích (lời gọi tới code sinh ra là có thật), và gắn thuộc tính `go:generated` để dead code và giao diện có thể lọc. Bỏ `vendor/` và `testdata/`. |
| G10 | cgo, `go:linkname`, assembly (`.s`), template | **Ngoài phạm vi.** Lời gọi `C.xxx` là external. Ghi vào giới hạn. |

## Thư viện

- Backend: `tree-sitter-go` (grammar tree-sitter thuộc diện đã duyệt). Sửa cả
  `pyproject.toml` và `requirements*.txt`; ghi phiên bản và giấy phép vào kết quả giai đoạn 0.
- `go.mod` và `go.work` là văn bản dòng; tự đọc, có giới hạn kích thước như file nguồn. Không
  gọi lệnh `go`, vì máy chủ quét không có toolchain Go và không được chạy code của repo.
- Frontend: `CodeView.tsx` hiện chỉ tô màu Python và JS/TS. Thêm `@codemirror/lang-go`
  (gói ngôn ngữ CodeMirror thuộc diện đã duyệt) nếu muốn tô màu Go; nếu không thì để chữ thường
  như Java và C# hiện nay.

## Bố cục mã

```
analysis/languages/go.py               # GoLanguage: contribute(), thêm node và cạnh
analysis/parsing/go/
    model.py                           # GoFile, GoType, GoFunc, GoCall, GoImport (dataclass)
    extractor.py                       # duyệt cây tree-sitter -> GoFile
analysis/resolve/
    go_modules.py                      # go.mod, go.work, import path -> thư mục
    go_resolver.py                     # suy kiểu, method set, interface, chọn đích
    go_library.py                      # kiểu trả về của một số hàm thư viện chuẩn hay dùng
```

## Discover

- Đuôi `.go`. Đọc thêm `go.mod` và `go.work` (không phải node).
- Bỏ `vendor/`, `testdata/`, và thư mục bắt đầu bằng `_` hoặc `.`, như quy tắc của công cụ Go.

## Node và ID

| Thành phần Go | Node | ID |
|---|---|---|
| Hàm `func F()` | FUNCTION | `<file>::F` |
| Method `func (r *T) M()` | METHOD | `<file>::T.M` |
| `type T struct` / `type T interface` / `type T int` | CLASS (thuộc tính `go:kind`) | `<file>::T` |
| Method khai báo trong interface | METHOD (không thân) | `<file>::T.M` |
| Hàm `init()` (có thể nhiều trong một file) | FUNCTION | `<file>::init`, `<file>::init#2` |
| Hàm literal gán cho biến cấp package | FUNCTION | `<file>::tên_biến` |

Generic (`func Map[T any]`, `type List[T any]`) giữ tên không có tham số kiểu, vì Go không cho
hai khai báo cùng tên trong một package.

## Resolve lời gọi (`go_resolver.py`)

Thứ tự:

1. `F()` không qualifier: tìm trong package hiện tại (mọi file cùng thư mục, cùng tên
   package; `package x_test` là package riêng nhưng thấy được `x` qua import). Hàm dựng sẵn
   (`len`, `append`, `make`, `panic`...) là external.
2. `pkg.F()` với `pkg` là tên import (kể cả alias, `.` import): import path nội bộ thì tìm
   trong thư mục đó (high, `via = "import"`); ngoài repo thì external.
3. `x.M()`: suy kiểu `x` theo thứ tự tham số và receiver, `var x T`, `x := T{}`/`&T{}`/`new(T)`,
   `x := F()` (kiểu trả về đầu tiên; `a, err := F()` lấy theo vị trí), field của struct, phần
   tử của `range` trên slice hoặc map có kiểu biết trước, type assertion `x.(T)` và
   type switch. Sau đó tìm method trong method set của kiểu, kể cả method đẩy lên từ embedding
   (G6). Con trỏ và giá trị coi như cùng kiểu.
4. Kiểu là interface: áp dụng G5.
5. Chuỗi gọi `a.B().C()`: dùng kiểu trả về của `B`; `go_library.py` cho kiểu trả về của các hàm
   chuẩn hay gặp (`errors.New`, `fmt.Errorf`, `context.WithCancel`...) để không đứt chuỗi.
6. `go f()` và `defer f()` là lời gọi bình thường.
7. Hàm truyền như giá trị (`http.HandleFunc("/", h.serve)`, `sort.Slice(xs, less)`) thành
   **REFERENCES**, như các họ khác.

Lời gọi không tìm ra giữ `reason` như hiện nay (`unknown_receiver`, `not_found`...), và
`python -m explorer.analysis` in được số theo `via`/`reason` cho Go.

## Cạnh khác

- INHERITS: embedding (G6).
- OVERRIDES: không có trong Go. Quan hệ "type T cài đặt interface I" chỉ ghi vào
  thuộc tính, để không sinh số cạnh lớn; sẽ cân nhắc thêm cạnh nếu giao diện cần.
- USES_FIXTURE: không có fixture kiểu pytest. Xem nhận diện test.

## Nhận diện bài test

- File `_test.go`: hàm `TestXxx(t *testing.T)`, `BenchmarkXxx`, `FuzzXxx`, `ExampleXxx` là
  test. Hàm khác trong `_test.go` là helper (không phải test, nhưng nằm trong file test).
- testify suite: method `TestXxx` của struct có embedding `suite.Suite`.
- `TestMain(m *testing.M)` là setup của package.
- Test con `t.Run("tên", func(t *testing.T) {...})` không thành node riêng.

## Điểm vào (dead code)

- `main()` trong package `main`, và mọi `init()`.
- Identifier viết hoa (exported) trong package không phải `main` có thể được dùng từ ngoài
  repo, nên dead code chỉ báo chúng ở mức "có thể" như các họ khác.
- Method thoả mãn interface của thư viện chuẩn hay gặp (`ServeHTTP`, `String`, `Error`,
  `MarshalJSON`, `Len`/`Less`/`Swap`...) coi như được dùng.

## Đánh giá

Theo mục "Đánh giá phải khách quan" trong `CLAUDE.md`:

- **Tập tinh chỉnh**: fixture tự viết cho từng mục ở phần Resolve, cộng một repo Go cá nhân
  của người dùng (nếu có) hoặc hai repo công khai người dùng đồng ý, như đã làm với C#. Repo
  tinh chỉnh phải bị loại khỏi danh sách đề cử tập kiểm tra.
- **Tập kiểm tra**: 4 repo công khai do người dùng hoặc một nguồn độc lập đề cử chỉ dựa trên
  metadata, chốt commit trong `docs/benchmarks/go-testset.md` **trước khi** viết resolver, rồi
  đóng băng tool trước khi chấm. Claude không chọn repo. Nhóm đề xuất:
  1. thư viện nhiều interface (ví dụ một thư viện I/O hoặc logging);
  2. dịch vụ web hoặc gRPC nhiều package;
  3. CLI có cobra hoặc tương tự, nhiều hàm truyền như giá trị;
  4. repo có test dày và testify suite, có file theo hệ điều hành.
- **Số báo cáo**: lời gọi theo `kind`, `via`, `reason`; số cạnh mỗi loại; số node test; thời
  gian phân tích. Mẫu gán nhãn và cách chấm như tập Java (phần A chọn đều để ước lượng recall,
  phần B theo kết quả tool để tính precision); ghi rõ ai gán nhãn.
- **Hiệu năng**: đo trên một repo lớn (vài nghìn file `.go`) và ghi vào
  `docs/benchmarks/core-public-repos.md` trước khi coi là xong.

## Giai đoạn

| Giai đoạn | Nội dung | Xong khi |
|---|---|---|
| 0 | Cài thử grammar trên `tree-sitter 0.26`; parse mẫu tự viết (generic, type set trong interface, method value, struct tag, label, `//go:build`, raw string, nhiều giá trị trả về); chốt tập tinh chỉnh và tập kiểm tra | Ghi phiên bản chạy được và cú pháp grammar không đọc được; `go-testset.md` đã commit |
| 1 | Discover, `go.mod`/`go.work`, node, index package, import và alias, lời gọi bước 1–3 và 6, INHERITS (G6), IMPORTS (G7), build variant (G4), nhận diện test, điểm vào | Unit test cho từng mục; chạy được trên tập tinh chỉnh; `ruff`, `mypy` sạch |
| 2 | Interface và method set (G5), chuỗi gọi và `go_library` (bước 5), REFERENCES, code sinh ra (G9), testify | Số đo trên tập tinh chỉnh; đóng băng tool rồi chấm tập kiểm tra |
| 3 | Generic sâu hơn (suy tham số kiểu), closure gán cho biến cục bộ, tô màu Go ở frontend nếu được duyệt | Chấm lại tập kiểm tra, ghi rõ là lần thứ hai |

Mỗi giai đoạn là một nhánh và một PR riêng, tăng `PIPELINE_VERSION` khi đồ thị đổi. Khi đổi
resolver ở giai đoạn sau, so sánh đồ thị trước/sau trên tập tinh chỉnh, và chạy lại các repo
Python, Java, TS, C# để chắc chúng không đổi.

## Kết quả giai đoạn 0 (08/12/2026)

- **Phiên bản chạy được**: `tree-sitter 0.26.0` với `tree-sitter-go 0.25.0` (ABI 15, giấy
  phép MIT). Đã thêm `tree-sitter-go>=0.25` vào `pyproject.toml` và `requirements.txt`.
- **Mẫu tự viết** (2 file, script và mẫu nằm ngoài repo): parse không lỗi với `//go:build`,
  import có alias, `.` và `_`, `//go:embed`, `iota`, interface có type set (`~int | ...`) và
  interface nhúng interface, struct embedding (cả `*pkg.T`), struct tag, field kiểu hàm, generic
  type và generic function (nhiều tham số kiểu, ràng buộc), method trên `*List[T]`, variadic,
  kết quả có tên, nhiều giá trị trả về, `defer`, `go`, method value (`fn := s.handle`), type
  assertion, type switch, label với `break`/`continue`, `select`, raw string nhiều dòng, channel
  có hướng, func literal, composite literal (slice, map, generic), gọi qua phần tử map
  (`m["a"]()`), chuỗi gọi, nhiều `init()`, hàm literal gán cho biến package; file test có
  `package x_test`, `TestMain`, `t.Run`, `Benchmark`, `Fuzz`, `Example`, testify suite.
- **Hình dạng cây cần nhớ cho giai đoạn 1**:
  - Method là `method_declaration` với field `receiver` (một `parameter_list`), `name` là
    `field_identifier`. Receiver generic là `pointer_type` → `generic_type`; lấy tên type từ
    field `type` của `generic_type`.
  - Field nhúng (embedding) là `field_declaration` **không có** field `name`, chỉ có `type`
    (`type_identifier` hoặc `qualified_type`; dấu `*` không tạo `pointer_type`).
  - Trong interface, cả interface nhúng lẫn type set đều là `type_elem`. Interface nhúng là
    `type_elem` chỉ có một `type_identifier`/`qualified_type`; có `|` hoặc `negated_type` là
    ràng buộc kiểu, không phải nhúng.
  - Alias `type A = B` là nút `type_alias`, khác `type_spec`.
  - `var x, y = f()` cho nhiều field `name` trong một `var_spec`; `:=` là
    `short_var_declaration` với `left`/`right` là `expression_list`.
  - Lời gọi là `call_expression` với `function` là `identifier`, `selector_expression`
    (`operand`, `field`), `index_expression` (gọi qua map hoặc slice) hoặc lời gọi generic
    tường minh.
  - Không phân biệt được `pkg.F()` với `x.M()` ở mức cú pháp: cả hai là `selector_expression`
    với `operand` là `identifier`. Resolver phải tra tên import trước.
- **Hai repo tinh chỉnh** (đo bằng script ngoài repo; thời gian gồm cả duyệt cây bằng Python):

  | Repo | File `.go` | File có lỗi parse | `call_expression` | `function_declaration` | `method_declaration` | File có `//go:build` | Tên định nghĩa ở nhiều file cùng thư mục |
  |---|---|---|---|---|---|---|---|
  | gin | 99 | 0 | 9.453 | 912 | 430 | 12 | 2 |
  | node_exporter | 205 | 0 | 8.468 | 512 | 311 | 186 | 30 |

  node_exporter có 30 tên được định nghĩa ở nhiều file theo hệ điều hành trong cùng package,
  nên G4 (cạnh tới mọi bản) cần làm ngay giai đoạn 1, không đợi giai đoạn 2. Mỗi repo có một
  `go.mod` ở gốc.
- **Chưa xong**: `go-testset.md` chờ nguồn độc lập đề cử.

## Kết quả giai đoạn 1 (08/12/2026)

Viết trước khi có tập kiểm tra: tập kiểm tra do nguồn độc lập đề cử chỉ từ metadata, nên viết
resolver trước không làm lộ thông tin của tập kiểm tra. Tool sẽ được đóng băng trước khi chấm.

### Đã làm

- `parsing/go/` (model, extractor), `resolve/go_modules.py`, `resolve/go_resolver.py`,
  `languages/go.py`; đăng ký trong `LANGUAGES`; `PIPELINE_VERSION` 20 → 21; `go` trong
  `frontend/src/api/languages.ts`.
- Node và ID theo bảng ở trên (G3); method khai báo ở file khác type thì cha là file.
- Resolve bước 1–4 và 6: hàm cùng package và import `.`, `pkg.F()`, method qua kiểu receiver
  (tham số, receiver, `var`, `:=` kể cả nhiều giá trị trả về, `new`/`make`/`&T{}`, field, `range`
  trên slice/map/chan, type assertion, type switch), method đẩy lên từ field nhúng, gọi qua
  interface tới method của interface, method expression `T.M`.
- Build variant (G4): cạnh tới mọi bản, medium. Kiểu khai báo lại theo hệ điều hành được tìm
  field trong mọi bản.
- INHERITS cho embedding (G6), IMPORTS theo symbol dùng thật (G7), nhận diện test (`TestXxx`...,
  testify suite), USES_FIXTURE tới `TestMain` và setup của suite, điểm vào (`go:main`,
  `go:init`, `go:exported`, `go:interface`, `go:abstract`). Dead code bỏ qua file `_test.go`.
- Unit test: `tests/unit/test_go.py` (14 test). 518 unit test pass (không chạy test cần DB);
  `mypy` sạch; `ruff` chỉ còn 8 lỗi cũ trong `assistant/knowledge.py`.
- Đồ thị Humanizer (C#) và fastify (TS) trước và sau giống hệt, trừ `pipeline_version`. Các repo
  tinh chỉnh của ngôn ngữ khác không có file `.go`.

### Khác kế hoạch

- **Kết quả của lời gọi ra ngoài repo** (`w := httptest.NewRecorder(); w.Body.String()`) là kiểu
  ngoài repo, `via = "external_chain"`, như Java. Đây là ước lượng: hàm generic của thư viện
  (`slices.Clone(xs)`) có thể trả kiểu trong repo. Không có quy tắc này, gin có 966 lời gọi
  `unknown_receiver`; có nó còn 52.
- **Struct không tên** (`for _, tt := range []struct{...}{...}` của test dạng bảng) được suy kiểu
  field.
- **Vị trí của tên cục bộ tính theo cột**: tên khai báo bằng `:=`/`var` chỉ có hiệu lực sau
  câu khai báo, nên `user, err := user.Current()` vẫn gọi package `user`.
- `go.work` không được đọc: mỗi module trong workspace đã có `go.mod` riêng.
- Lời gọi qua interface dùng `via = "annotation"` (medium), không phải high như mục G5 ghi.
- Chưa gắn thuộc tính `go:kind` cho type.

### Số đo trên tập tinh chỉnh (Claude tự đo, chưa gán nhãn)

| Repo | File | Thời gian | resolved | external | unresolved | CALLS high / medium | IMPORTS | INHERITS |
|---|---|---|---|---|---|---|---|---|
| gin | 98 | 1,1 s | 3.597 | 5.550 | 263 | 1.268 / 1.309 | 42 | 14 |
| node_exporter | 205 | 1,2 s | 1.174 | 7.201 | 95 | 554 / 237 | 1 | 3 |

- gin, unresolved theo lý do: `func_value` 188 (gọi qua biến hoặc field kiểu hàm),
  `unknown_receiver` 52 (phần lớn là `engine()` của `ginS`: biến package tạo bằng
  `sync.OnceValue`), `conversion` 21, `unknown_name` 2. `build_variant` 182 lời gọi, đều do
  `binding.go` và `binding_nomsgpack.go` khai báo cùng tên.
- node_exporter: `func_value` 74, `conversion` 21, không còn `unknown_receiver`. `build_variant`
  23.
- Đã xem mẫu ngẫu nhiên các lời gọi `assigned`, `annotation`, `inherited_external`,
  `build_variant` trên gin và đối chiếu với mã nguồn: các mẫu đã xem đều đúng. Đây là kiểm tra
  của Claude, không phải nhãn độc lập.

### Chưa làm (giai đoạn 2 và 3)

- DISPATCHES từ method của interface tới các kiểu cài đặt (G5). Hiện method chỉ được gọi qua
  interface có thể bị dead code liệt kê.
- REFERENCES (hàm truyền như giá trị), `go_library.py`, code sinh ra (G9).
- Type khai báo trong thân hàm, suy tham số kiểu của generic, closure gán cho biến cục bộ.
- Tô màu Go ở frontend, đo hiệu năng trên repo lớn, chấm tập kiểm tra.

## Kết quả giai đoạn 2 (08/12/2026)

### Đã làm

- **G5, gọi qua interface**: kiểu trong repo thoả mãn interface trong repo nếu có đủ tên method,
  cùng số tham số và số kết quả (không so kiểu tham số). Mỗi method cài đặt có cạnh
  **OVERRIDES** tới method của interface, kể cả method được đẩy lên từ field nhúng. Interface
  nhúng interface thư viện chuẩn hay gặp (`error`, `fmt.Stringer`, `io.Reader`...) chỉ so tên;
  nhúng interface ngoài repo khác thì bỏ qua interface đó.
- **REFERENCES**: hàm hoặc method dùng như giá trị ở đối số, vế phải phép gán, `return`, phần tử
  composite literal, giá trị gửi vào channel, và giá trị của biến cấp package.
- **`go_library.py`**: kiểu trả về của hàm generic thư viện chuẩn suy từ đối số đầu
  (`slices.Clone`, `slices.Max`, `maps.Clone`, `cmp.Or`, `sync.OnceValue`...).
- **G9**: file có `// Code generated ... DO NOT EDIT.` trước `package` (kể cả xuống dòng CRLF):
  mọi node mang decorator giả `go:generated`, được coi là điểm vào.
- **Bản theo hệ điều hành của file gọi**: file gọi có hậu tố GOOS (`_linux.go`) thì chỉ nối
  tới bản cùng hệ điều hành và bản không hậu tố (`narrow_variants`).
- `PIPELINE_VERSION` 21 → 22. Thêm 5 unit test (19 test Go); 523 unit test pass (không chạy
  test cần DB); `mypy` sạch; `ruff` chỉ còn 8 lỗi cũ trong `assistant/knowledge.py`.

### Khác kế hoạch

- G5 dùng cạnh **OVERRIDES** (method cài đặt → method của interface) thay cho DISPATCHES theo
  từng lời gọi với ngưỡng 5. Lý do: `impact`, `trace` và dead code của Java, C#, TS đã đi theo
  OVERRIDES, nên Go dùng chung cơ chế; số cạnh tỉ lệ với số bản cài đặt, không với số lời gọi.
- Testify (dự kiến ở giai đoạn 2) đã làm ở giai đoạn 1.

### So sánh đồ thị giai đoạn 1 → 2 (Claude tự đo, chưa gán nhãn)

| Repo | CALLS | OVERRIDES | REFERENCES | IMPORTS | `unknown_receiver` |
|---|---|---|---|---|---|
| gin | 2.577 → 2.619 (+42) | 0 → 169 | 0 → 19 | 42 → 43 | 52 → 10 |
| node_exporter | 791 → 758 (−33) | 0 → 125 | 0 → 116 | 1 → 1 | 0 → 0 |

- gin +42 CALLS: `ginS` gọi method của `*gin.Engine` qua `engine()` (`sync.OnceValue`).
- node_exporter −33 CALLS: cạnh từ file của một hệ điều hành sang bản của hệ điều hành khác
  (`cpu_freebsd.go` → `cpu_netbsd.go::getCPUTimes`).
- Mẫu OVERRIDES và REFERENCES đã xem đều đúng (ví dụ `zfsCollector.Update` →
  `Collector.Update`, `registerCollector(..., NewStatCollector)` trong `init`).
- Đồ thị Humanizer (C#) và fastify (TS) không đổi.

### Hiệu năng trên repo lớn (hashicorp/terraform, Claude tự đo)

Repo `hashicorp/terraform` commit `05569c58bd89` (clone nông): 2.087 file `.go`, 11 `go.mod`,
44 MB. Chạy `python -m explorer.analysis` (không ghi DB), Windows, một tiến trình.

| Bản | Thời gian |
|---|---|
| Trước tối ưu (3 lần) | 45,99 / 44,54 / 45,03 giây |
| Đọc kiểu `pkg.Type` bằng tree-sitter `Query` (chạy trong C) | 37,33 giây |
| Bỏ qua node lá khi duyệt thân hàm | 31,66 giây |

- Đồ thị trước và sau hai tối ưu giống hệt (so từng node, cạnh và ref).
- Node: 207 thư mục, 2.087 file, 7.460 hàm, 3.058 type, 12.072 method.
- Lời gọi: 76.882 resolved, 97.981 external, 8.547 unresolved (`func_value` 5.930, `conversion`
  1.655, `unknown_receiver` 910, `unknown_method` 52).
- Cạnh: CALLS 50.952 (high 28.159, medium 22.793), IMPORTS 10.461, OVERRIDES 3.817,
  USES_FIXTURE 2.307, REFERENCES 805, INHERITS 317.
- Phần còn nặng nhất (cProfile): duyệt thân hàm trong `extractor.py` (`_body`, `expr`, `_text`),
  rồi `parse` của tree-sitter (~5 giây, không giảm được từ Python), rồi resolve.
- **Chưa đo bộ nhớ đỉnh**: `PeakWorkingSet64` của PowerShell trả 0, và chưa cài `psutil`.

### Chưa làm

- Đo bộ nhớ đỉnh trên repo lớn.
- ~~Sửa ba lỗi tìm thấy khi chấm tập kiểm tra~~: đã sửa (gọi hàm generic có đối số kiểu,
  `//go:build` khi chọn bản theo hệ điều hành, thành viên qua field nhúng ngoài repo;
  `pipeline_version` 23) và chấm lần hai, xem `docs/benchmarks/go-testset.md`.
- Giai đoạn 3: type khai báo trong thân hàm, suy tham số kiểu, closure gán cho biến cục bộ,
  tô màu Go ở frontend.

## Giới hạn đã biết (dự kiến)

- Không chạy `go` toolchain: không biết build tag nào đang bật (G4), không thấy code do
  `go generate` sinh mà chưa commit.
- Suy kiểu gần đúng: không suy tham số kiểu của generic phức tạp; hàm trả về interface chỉ biết
  interface, không biết kiểu cụ thể.
- Lời gọi qua biến kiểu hàm, map hàm, reflection, `go:linkname` không thành cạnh CALLS (chỉ
  REFERENCES ở chỗ hàm được truyền đi).
- Thư viện ngoài (kể cả thư viện chuẩn) là external; method set của kiểu thư viện ngoài chỉ
  biết qua `go_library.py`.
- cgo, assembly, template (G10).
- Cạnh tới mọi bản build variant (G4) làm impact rộng hơn thực tế trên một hệ điều hành.

## Câu hỏi cho người dùng

1. ~~Chọn Go làm ngôn ngữ tiếp theo (G0)~~: đã chọn Go (08/12/2026).
2. ~~Duyệt G1–G10~~: đã duyệt theo đề xuất ngày 08/12/2026.
3. ~~Có repo Go cá nhân nào dùng làm tập tinh chỉnh không?~~ Không có (08/12/2026). Claude
   đề xuất hai repo công khai, người dùng đồng ý cùng ngày. Nếu repo nào trùng danh sách đề cử tập
   kiểm tra thì thay repo tinh chỉnh, không thay repo kiểm tra.
   - `gin-gonic/gin`: web framework nhiều interface, middleware truyền như giá trị, test
     testify. Commit `eb4d4b52e5a0` (28/11/2026), 99 file `.go`, 40 file test.
   - `prometheus/node_exporter`: nhiều file theo hệ điều hành (G4), collector đăng ký qua
     `init()` và interface (G5). Commit `bc4cd4e44773` (06/12/2026), 205 file `.go`,
     46 file test.
4. ~~Ai đề cử 4 repo tập kiểm tra~~: một nguồn độc lập (người dùng chọn ngày 08/12/2026),
   chỉ dựa trên metadata như tập Java và C#. Người dùng tự gửi yêu cầu đề cử và chuyển kết quả
   lại; Claude không chọn hay sửa danh sách.

## Nguồn tham khảo

Sẽ đọc phần Go của codebase-memory-mcp và Graphify (nếu có) để học ý tưởng, ghi nguồn tại đây
và trong docstring; không chép code hay cấu trúc file.
