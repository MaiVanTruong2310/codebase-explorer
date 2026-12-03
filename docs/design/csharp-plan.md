# C# (plan)

Trạng thái: **C1–C10 đã duyệt theo đề xuất (03/12/2026)**. Giai đoạn 0 xong phần thử grammar
và chạy trên tập tinh chỉnh; **giai đoạn 1 và phần lớn giai đoạn 2 đã có code** (xem "Kết quả
giai đoạn 1 và 2"). Còn chờ tập kiểm tra để đóng băng tool và chấm. Ngày viết: 03/12/2026.

Mục tiêu: thêm họ ngôn ngữ `csharp`. Họ này nhận `.cs`, cài `Language` trong
`analysis/languages/base.py` giống `python.py`, `java.py`, `typescript.py`, rồi ghi vào
`GraphBuilder` chung. Các truy vấn trong `store/queries/` không phải đổi: chúng chỉ đọc node,
cạnh và `nodes.is_test`.

C# gần Java nhất trong ba họ đã có: kiểu tĩnh, class, overload, kế thừa đơn và interface. Vì vậy
kế hoạch này dựng theo khuôn của Java (`java_resolver.py`, gồm `_TypeTable` cho type trùng tên
đầy đủ và cách chọn overload đã vá ở các vòng kiểm toán 1–4), cộng thêm những điểm C# khác Java:

- `using` nhập cả **namespace**, không nhập một type; namespace không gắn với thư mục.
- `global using` và **implicit usings** của SDK (`<ImplicitUsings>enable</ImplicitUsings>`)
  có hiệu lực cho cả project, không nằm trong file đang xét.
- **partial class**: một type nằm ở nhiều file.
- **Extension method**: `x.Where(...)`, `services.AddFoo()` là lời gọi tới method static của
  một static class khác.
- **Property** có thân (getter, setter) là code chạy thật; `override` và `new` là từ khoá
  tường minh.
- Nhiều project trong một solution (`.sln`, `.csproj`, `ProjectReference`).

Ý tưởng lấy từ dự án khác (nếu có) được ghi ở mục "Nguồn tham khảo". Mọi cài đặt tự viết theo
mô hình dữ liệu của dự án này.

## Quyết định (đã duyệt theo đề xuất, 03/12/2026)

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| C1 | Grammar | `tree-sitter-c-sharp` trên PyPI (bản mới nhất 0.24.0). Bước 0 kiểm tra ABI với `tree-sitter 0.26.0` đang dùng, giống TS. |
| C2 | Node cho property | Property có thân (`get { ... }`, `set { ... }`, `=> expr`) thành **một node METHOD** `A.Name`, gộp getter và setter như cách đã làm cho `@property` Python. Auto-property (`{ get; set; }`) không thành node; chỉ ghi kiểu để suy receiver. |
| C3 | Lời gọi property (`x.Name`) có phải cạnh CALLS không? | **Có, chỉ với property có thân trong repo** (`via` như lời gọi method), vì impact và trace cần đi qua logic trong getter. Truy cập auto-property không tạo cạnh. |
| C4 | partial class | **Một TypeInfo gộp mọi phần**, mỗi phần vẫn là một node CLASS riêng theo file (`<file>::A`) để giữ quy ước ID. Method thuộc node của file chứa nó. INHERITS lấy từ mọi phần. |
| C5 | IMPORTS | `using X.Y;` nhập cả namespace, nên **không tạo cạnh file → file cho mọi file trong namespace** (sẽ nổ số cạnh). Cạnh IMPORTS chỉ tạo cho `using static X.Y.T`, `using A = X.Y.T` (nhập đúng một type), và từ file tới file định nghĩa của type được dùng thật (lớp cha, kiểu khai báo, `new T()`), giống ý nghĩa "phụ thuộc" của `file_neighbors`. |
| C6 | implicit usings | Đọc `<ImplicitUsings>` trong `.csproj` gần nhất; nếu bật thì thêm danh sách namespace mặc định theo SDK (`Microsoft.NET.Sdk`, `.Web`, `.Worker`) do mình tự ghi trong code. Không đọc file `obj/*.GlobalUsings.g.cs` vì đó là file sinh ra. |
| C7 | Đoán theo tên khi không biết kiểu receiver | **Không đoán**, giống Java và TS (`reason = "unknown_receiver"`). |
| C8 | Extension method | Giai đoạn 2. Tìm theo tên method trong các static class có method `this T` mà namespace của chúng được `using` (hoặc cùng namespace); lọc theo kiểu `this` nếu biết kiểu receiver. Extension của BCL (LINQ) là external. |
| C9 | Gọi qua interface và DI | Giai đoạn 2. Dùng `implementers` (gồm lớp con của class cài đặt, như bản vá TS vòng 3). Không đọc đăng ký DI (`AddScoped<IFoo, Foo>()`) ở giai đoạn này; ghi vào giới hạn. |
| C10 | Razor (`.cshtml`, `.razor`), `.csx`, Unity | **Ngoài phạm vi.** Chỉ `.cs`. Ghi vào giới hạn đã biết. |

## Thư viện

- Backend: `tree-sitter-c-sharp` (grammar tree-sitter thuộc diện đã được duyệt). Sửa cả
  `pyproject.toml` và `requirements*.txt`. Ghi phiên bản chạy được và giấy phép vào mục kết
  quả giai đoạn 0.
- Đọc `.csproj` và `.sln`: `.csproj` là XML, dùng `xml.etree.ElementTree` của thư viện chuẩn
  (chặn entity ngoài, kích thước giới hạn như file nguồn). `.sln` là văn bản dòng, tự đọc.
- Frontend: kiểm tra cách `CodeView.tsx` đang tô màu Java. Nếu cần gói mới để tô màu C#
  (ví dụ chế độ `csharp` của `@codemirror/legacy-modes`), dừng lại hỏi trước khi thêm.

## Bố cục mã

```
analysis/languages/csharp.py          # CSharpLanguage: contribute(), thêm node và cạnh
analysis/parsing/csharp/
    model.py                           # CsFile, CsType, CsMethod, CsCall, CsUsing (dataclass)
    extractor.py                       # duyệt cây tree-sitter -> CsFile
analysis/resolve/cs_projects.py        # .sln/.csproj: project, ProjectReference, ImplicitUsings
analysis/resolve/cs_resolver.py        # CsIndex (namespace, type, partial) và CsResolver
analysis/resolve/cs_library.py         # kiểu trả về BCL hay gặp (List<T>, Task<T>, LINQ...)
analysis/test_detection.py             # nhận diện test xUnit/NUnit/MSTest
```

Phần dùng chung được với Java (chọn overload theo số và kiểu đối số, `_TypeTable` ưu tiên bản
gần file, bảng kiểu final/đóng hộp) sẽ **tách ra module chung** thay vì chép, nếu khi viết thấy
khớp đủ. Nếu không khớp (C# có `int` là `System.Int32`, `string` là `System.String`, chuyển đổi
ngầm do người dùng định nghĩa) thì viết riêng và ghi lý do.

## Discover

- Đuôi nhận: `.cs`.
- `skip_dirs` riêng: `bin`, `obj`, `packages`, `.vs`, `TestResults`, `artifacts`.
- Bỏ file sinh ra theo tên: `*.g.cs`, `*.g.i.cs`, `*.Designer.cs`, `*.generated.cs`,
  `*.AssemblyInfo.cs`, `GlobalUsings.g.cs`. File có dòng đầu `// <auto-generated>` cũng bỏ
  (chỉ đọc vài trăm byte đầu).
- Giới hạn kích thước và số file dùng chung (`discover/limits.py`).

## Node và ID

ID giữ đúng quy ước: `<file>::<tên trong file>`, không chứa số dòng. Namespace **không** nằm
trong qualname (giống Java bỏ package), để ID ngắn và ổn định khi đổi namespace.

| Cú pháp | Loại node | qualname |
|---|---|---|
| `class`, `struct`, `record`, `record struct`, `interface`, `enum` | CLASS | `A`, lồng: `A.B` |
| method, `static` method, method của interface có thân | METHOD | `A.M(int,string)` (kèm chữ ký như Java, vì có overload) |
| constructor, static constructor | METHOD | `A.<init>(...)`, `A.<clinit>()` |
| property, indexer có thân (C2) | METHOD | `A.Name`, `A.this[int]` |
| local function | FUNCTION | `A.M(int).helper` |
| top-level statements (`Program.cs`) | FUNCTION | `<Main>$`, giống tên compiler sinh |
| `[Fact]`, `[Test]`... | METHOD, `is_test` | như method thường |

Operator (`operator +`), event có thân (`add`/`remove`), finalizer: giai đoạn 3 hoặc ghi giới
hạn. Lambda và anonymous method không thành node; lời gọi bên trong gán cho phạm vi có tên gần
nhất, như Java và TS.

## Index type và `using`

- **Type**: khoá theo tên đầy đủ `Namespace.A.B` (namespace khối, namespace file-scoped
  `namespace X;`, namespace lồng). Trùng tên đầy đủ giữa hai project dùng cách của `_TypeTable`:
  ưu tiên bản cùng project (`.csproj` chứa file), rồi bản có nhiều thư mục đầu chung nhất.
- **partial**: mọi phần cùng tên đầy đủ, cùng project được gộp vào một TypeInfo (C4).
- **Tên kiểu như viết trong file**, tìm theo thứ tự của compiler C# (đơn giản hoá):
  1. type lồng của type hiện tại và các type bao ngoài;
  2. type trong namespace hiện tại, rồi các namespace cha (`A.B.C` → `A.B` → `A`);
  3. alias `using X = ...`;
  4. type trong các namespace được `using` (file, rồi `global using` của project, rồi implicit
     usings C6). Nhiều namespace cùng có tên đó thì là ambiguous, không chọn bừa;
  5. tên đầy đủ viết thẳng (`System.IO.File`), `global::`;
  6. còn lại: external nếu có `using` tới namespace ngoài repo, không thì không biết.
- Từ khoá kiểu (`int`, `string`, `object`, `bool`...) là type BCL (`System.Int32`...), external.

## Resolve lời gọi (`cs_resolver.py`)

Mỗi lời gọi ra một `Resolution` như các họ khác; `via` dùng chung bảng `confidence.py`.

| Thứ tự | Trường hợp | `via` | Mức |
|---|---|---|---|
| 1 | `M()` không qualifier: method của type hiện tại, lớp cha, type bao ngoài; `using static` | `self` / `import` | high |
| 2 | `this.M()`, `base.M()`, `this(...)`, `base(...)` | `self` / `super` | high |
| 3 | `T.M()` gọi static, `new T(...)` (`T` tìm theo mục trên), `new()` có kiểu đích | `scope` / `import` | high |
| 4 | `x.M()` với `x` khai báo kiểu (`Foo x`, tham số, field, property, `out Foo x`, pattern `is Foo f`) | `annotation` | medium |
| 5 | `var x = new Foo()`, `var x = Foo.Create()` (biết kiểu trả về) | `assigned` | medium |
| 6 | chuỗi gọi qua kiểu trả về (`a.GetB().Run()`), `cs_library` cho BCL hay gặp | `annotation` | medium |
| 7 | Gọi qua interface (C9) | `interface` | medium |
| 8 | Extension method (C8), giai đoạn 2 | `import` | medium |
| 9 | BCL, NuGet, `dynamic`, reflection | `builtin` / `import_external` | không tạo cạnh |
| 10 | Còn lại | | `unresolved_internal`, có `reason` |

Chọn overload: theo số đối số (tính tham số mặc định và `params`), rồi kiểu đối số đã biết, ưu
tiên overload không `params`, overload có kiểu trùng khít là cụ thể nhất. Đối số đặt tên
(`f(x: 1)`) dùng tên để khớp tham số. Không khớp số đối số thì **không nối** vào overload sai
(bài học vòng kiểm toán 3).

Mức `assigned`, `annotation`, `interface` để medium; chỉ nâng khi có số đo trên tập kiểm tra.

## Cạnh khác

- **INHERITS**: lớp cha và interface trong repo (`class A : B, I`). C# không phân biệt
  `extends`/`implements` trong cú pháp; phân loại bằng index (type nào là interface).
- **OVERRIDES**: method có từ khoá `override` nối tới method cùng chữ ký gần nhất ở lớp cha;
  method cài đặt interface (ngầm hoặc tường minh `void I.M()`) nối tới method của interface.
  `new` (ẩn method) không phải override.
- **REFERENCES**: method group truyền như giá trị (`list.ForEach(Print)`,
  `button.Click += OnClick`, `Func<int> f = Compute`), chỉ khi tìm được trong repo.
- **IMPORTS**: theo C5.

## Nhận diện bài test

- Method có attribute `[Fact]`, `[Theory]` (xUnit), `[Test]`, `[TestCase]`,
  `[TestCaseSource]` (NUnit), `[TestMethod]`, `[DataTestMethod]` (MSTest), kèm dạng có hậu tố
  `Attribute` và tên đầy đủ.
- Setup: constructor của class test (xUnit), `[SetUp]`, `[OneTimeSetUp]` (NUnit),
  `[TestInitialize]`, `[ClassInitialize]` (MSTest) → cạnh `USES_FIXTURE` từ mỗi test trong class
  tới method setup, như hook của TS. `IClassFixture<T>` của xUnit: giai đoạn 2.
- File test: project có tham chiếu gói test (`xunit`, `NUnit`, `MSTest.TestFramework`) trong
  `.csproj`, hoặc tên project kết thúc bằng `.Tests`/`.Test`/`.UnitTests`. Không dựa vào tên
  file vì C# không có quy ước tên file test.

## Điểm vào (dead code)

- `static Main`, top-level statements, `Program.cs`.
- ASP.NET Core: class có `[ApiController]` hoặc kế thừa `Controller`/`ControllerBase`, action
  public; handler trong minimal API (`app.MapGet("/x", Handler)` → REFERENCES tới `Handler`).
- Hosted service (`IHostedService.StartAsync`, `BackgroundService.ExecuteAsync`), middleware
  (`Invoke`/`InvokeAsync`), Razor Page handler (`OnGet`, `OnPost`).
- Method `override` của type ngoài repo (`Dispose`, `ToString`...) và method cài đặt interface
  ngoài repo: framework gọi, không phải dead code.
- Danh sách giữ trong `entry_points.py` như annotation Java.

## Thay đổi ngoài backend

- `graph.py`: hằng số `CSHARP = "csharp"`; tăng `PIPELINE_VERSION`.
- `frontend/src/api/languages.ts`: nhãn cho khoá mới.
- `CodeView.tsx`: tô màu C# (xem mục Thư viện).
- Landing và trang giá: ghi "Sắp có" cho C# cho tới khi giai đoạn 2 xong và có số đo trên tập
  kiểm tra (quy tắc landing trung thực).

## Đánh giá

Theo mục "Đánh giá phải khách quan" trong `CLAUDE.md`:

- **Tập tinh chỉnh**: một repo C# cá nhân của người dùng (nếu có), và fixture tự viết cho từng
  mục ở bảng resolve. Có thể thêm một repo công khai nhỏ do người dùng chọn.
- **Tập kiểm tra**: 4 repo công khai, chốt commit và ghi vào `docs/benchmarks/cs-testset.md`
  **trước khi** viết resolver, rồi đóng băng phiên bản tool trước khi chấm. Nhóm đề xuất:
  1. thư viện nhiều overload và generic;
  2. thư viện nhiều extension method;
  3. ứng dụng ASP.NET Core nhiều project (Clean Architecture, DI, interface);
  4. ứng dụng có test xUnit hoặc NUnit dày, có partial class.

  Repo do người dùng hoặc một nguồn độc lập đề cử chỉ dựa trên metadata, như tập Java. Claude
  không chọn repo sau khi đã xem mã nguồn của chúng.
- **Số báo cáo**: lời gọi theo `kind`, `via`, `reason`; số cạnh mỗi loại; số node test; thời
  gian phân tích. Mẫu gán nhãn và cách chấm như tập Java (phần A chọn đều để ước lượng recall,
  phần B theo kết quả tool để tính precision); ghi rõ ai gán nhãn.
- **Hiệu năng**: đo trên một solution lớn (vài nghìn file `.cs`) và ghi vào
  `docs/benchmarks/core-public-repos.md` trước khi coi là xong.

## Giai đoạn

| Giai đoạn | Nội dung | Xong khi |
|---|---|---|
| 0 | Cài thử grammar trên `tree-sitter 0.26`; parse mẫu tự viết (file-scoped namespace, record, primary constructor, pattern matching, `#if`, LINQ query, top-level statements, raw string); chốt tập kiểm tra | Ghi phiên bản chạy được và các cú pháp grammar không đọc được; `cs-testset.md` đã commit |
| 1 | Discover, đọc `.csproj` (project, ImplicitUsings), node (bảng Node và ID), index type theo namespace, `using`/alias/`using static`/`global using`, lời gọi bước 1–5 và 9, chọn overload, INHERITS, OVERRIDES, IMPORTS (C5), nhận diện test, frontend | Unit test cho từng mục; chạy được trên tập tinh chỉnh; `ruff`, `mypy` sạch |
| 2 | Chuỗi gọi và `cs_library` (bước 6), interface (C9), extension method (C8), property (C2, C3), REFERENCES, điểm vào ASP.NET Core, setup test | Số đo trên tập tinh chỉnh; đóng băng tool rồi chấm tập kiểm tra |
| 3 | Nhiều project (`ProjectReference`, ưu tiên bản cùng project khi trùng tên đầy đủ), partial gộp đầy đủ, operator, event, `IClassFixture`, đăng ký DI nếu số đo cho thấy cần | Chấm lại tập kiểm tra, ghi rõ là lần thứ hai |

Mỗi giai đoạn là một nhánh và một PR riêng, tăng `PIPELINE_VERSION` khi đồ thị đổi. Khi sửa
resolver ở giai đoạn sau, so sánh đồ thị trước/sau trên tập tinh chỉnh như các vòng kiểm toán.

## Kết quả giai đoạn 0 (03/12/2026)

- **Phiên bản chạy được**: `tree-sitter 0.26.0` với `tree-sitter-c-sharp 0.24.0` (ABI 15,
  giấy phép MIT). Đã thêm `tree-sitter-c-sharp>=0.24` vào `pyproject.toml` và
  `requirements.txt`.
- **Mẫu tự viết** (7 file, script và mẫu nằm ngoài repo): parse không lỗi với
  `global using`, `using static`, alias `using X = ...`, namespace file-scoped và namespace
  khối lồng nhau, generic có `where`, interface có method mặc định, partial class trên hai khối,
  partial method, triển khai interface tường minh (`void IDisposable.Dispose()`), static
  constructor, finalizer, record (có tham số mặc định), `readonly record struct`, primary
  constructor của class, `required`/`init`, property có thân, indexer, event, operator và
  conversion operator, enum, struct, switch expression với property/relational/list pattern,
  `is not null`, deconstruction, collection expression `[1, 2, 3]`, raw string và raw string
  nội suy `$$"""..."""`, `ref`, `stackalloc`, `??=`, `?.`, `yield return`, extension method,
  LINQ query syntax, attribute có đối số, `async`/`await using`, lambda, method group gán cho
  delegate, local function `static`, `lock`/`unsafe`/`checked`, top-level statements và
  minimal API, attribute test của xUnit/NUnit/MSTest.
- **Hình dạng cây cần nhớ cho giai đoạn 1**:
  - `file_scoped_namespace_declaration` **không bọc** các khai báo sau nó: các type là anh em
    của nút namespace, nên namespace phải áp cho phần còn lại của file. Namespace khối
    (`namespace_declaration`) thì bọc con như bình thường.
  - `#if`/`#elif`/`#else` (`preproc_if`, `preproc_elif`, `preproc_else`): **mọi nhánh đều có
    trong cây**, mỗi nhánh lồng trong nhánh trước. Method trùng tên giữa các nhánh sẽ trùng ID;
    giữ bản đầu như quy ước chung.
  - Top-level statements là các nút `global_statement`; hàm khai báo ở đó là
    `local_function_statement`.
  - `nameof(x)` cũng là `invocation_expression`: phải bỏ qua, không phải lời gọi.
  - Lời gọi: `invocation_expression` (field `function` là `identifier`,
    `member_access_expression`, `generic_name`...), `object_creation_expression`,
    `implicit_object_creation_expression` (`new()`), `constructor_initializer`
    (`: base(...)`, `: this(...)`).
  - Record và class có primary constructor mang `parameter_list` trực tiếp trên nút khai báo.
- **Frontend**: `CodeView.tsx` hiện cũng không tô màu Java (hiện chữ thường, xem chú thích
  trong file). C# làm giống vậy, không thêm gói frontend.
- **Tập tinh chỉnh** (người dùng đồng ý ngày 03/12/2026, clone nông vào thư mục tạm ngoài
  repo; số file `.cs` không tính `bin/`, `obj/`):

  | Repo | Commit | File `.cs` |
  |---|---|---|
  | `jasontaylordev/CleanArchitecture` | `cee5565745f81fdb37208a1ed6c53464af51460c` | 110 |
  | `Humanizr/Humanizer` | `4574b93883bf48e3f0f3bca73297054537317ab2` | 735 |

- **Parse trên tập tinh chỉnh**:
  - CleanArchitecture: 2/110 file lỗi. Cả hai là mã nguồn template của `dotnet new`
    (`templates/ca-use-case/...`) dùng `//#if` trong chú thích, nên sau khi bỏ chú thích còn hai
    khai báo trùng: đây không phải C# hợp lệ. Không bỏ qua được theo thư mục `.template.config`
    vì chính gốc repo cũng là một template. Giữ file, đánh dấu `has_error`, ghi vào giới hạn.
  - Humanizer: 7/735 file lỗi, đều do `#if` nằm giữa biểu thức (giữa các đối số của một lời gọi)
    hoặc giữa danh sách attribute trước một method. `#if` ở mức câu lệnh hoặc thành viên thì
    grammar đọc được cả hai nhánh, như ở mẫu tự viết.
  - Thời gian parse (không tính duyệt cây): Humanizer 735 file, 7,1 MB trong 2,8 s; file lớn nhất
    (811 KB, 13 nghìn dòng dữ liệu test) 0,3 s.
- **Thử tiền xử lý `#if`** (giữ nhánh đầu, xoá các nhánh `#elif`/`#else`, giữ số dòng):
  - Humanizer: file lỗi 7 → 2, nhưng nếu áp cho **mọi file** thì mất 63 lời gọi và 10 khai báo
    nằm trong nhánh `#else` (code thật, chạy ở target framework khác).
  - CleanArchitecture: không giảm lỗi, mất 24 lời gọi trong nhánh `#else`.
  - **Quyết định cho giai đoạn 1**: parse bình thường; chỉ khi file có lỗi parse và có `#if` thì
    parse lại bản đã tiền xử lý, dùng bản nào ít lỗi hơn. File không lỗi giữ cả hai nhánh. Ghi
    vào giới hạn: ở file phải tiền xử lý, code trong nhánh `#elif`/`#else` không được phân tích.
- **Chưa làm**: chốt tập kiểm tra `cs-testset.md`, chờ danh sách từ nguồn độc lập (câu hỏi 3).

## Kết quả giai đoạn 1 và 2 (03/12/2026)

Viết trước khi có tập kiểm tra (ngược thứ tự ở mục "Đánh giá"), vì tập kiểm tra do một nguồn
độc lập đề cử và Claude chưa xem repo nào trong đó; tool sẽ được đóng băng trước khi chấm.

### Khác kế hoạch

- **Không có model `CsFile/CsType/...` riêng**: extractor C# sinh ra model của Java
  (`JavaType`, `JavaMethod`, `JavaCall`, `Expr`, `Local`), mỗi namespace là một "unit"
  (`JavaFile` cùng `rel_path`). `CsFile` chỉ giữ phần riêng của C# (cha của local function,
  `override`/`new`, `partial`, extension, property, truy cập thành viên).
- **Resolver dùng chung thay vì `cs_resolver.py` viết lại**: `java_resolver.py` được tham số hoá
  bằng `Platform` (kiểu dùng không cần import, method của `Object`/`Enum`, lớp cha ngầm của
  record, bảng kiểu trả về, Spring Data, Lombok). Java dùng `JAVA_PLATFORM`; C# dùng
  `CSHARP_PLATFORM` (`resolve/cs_library.py`). `cs_resolver.py` chỉ là lớp con thêm extension
  method. Đồ thị của 11 repo tinh chỉnh Python/Java/TS (gồm jsoup, py4j, django) không đổi một
  cạnh hay node nào so với `main`.
- Thêm vào model chung, không ảnh hưởng Java: `Local.value` (biểu thức gán cho `var`, để suy
  kiểu lúc cần) và `JavaMethod.min_params` (tham số có giá trị mặc định).
- **Top-level statements**: class `Program` và method `Program.<Main>$()` (đúng tên compiler
  sinh), không phải FUNCTION `<Main>$`; local function ở đó là method static của `Program`, nên
  `app.MapPost("/x", CreateOrder)` thành REFERENCES tới `Program.CreateOrder()`.
- Đọc thêm `Directory.Build.props` (gần nhất phía trên project), vì cả hai repo tinh chỉnh bật
  `ImplicitUsings` ở đó chứ không ở `.csproj`.
- partial: chỉ gộp các phần khai báo `partial` (cùng tên đầy đủ, cùng project); nhiều class
  `Program` của các project ví dụ không có `.csproj` không bị gộp.

### Đã làm

- Giai đoạn 1: discover (`skip_dirs`, bỏ file sinh ra), node theo bảng "Node và ID", index type
  theo namespace (namespace cha trước `using`), `using`/alias/`using static`/`global using`,
  implicit usings (C6), lời gọi bước 1–5 và 9, chọn overload (số đối số có tính tham số mặc định,
  kiểu đối số, ưu tiên overload không phải điền giá trị mặc định), chọn lớp cha trong `: B, I`,
  INHERITS, OVERRIDES (`override` với lớp cha, cài đặt interface; `new` không ghi đè), IMPORTS
  (C5), nhận diện test xUnit/NUnit/MSTest và USES_FIXTURE tới constructor/`[SetUp]`, điểm vào
  (attribute ASP.NET Core, Azure Functions, setup test, `Main`/`<Main>$`), nhãn ngôn ngữ ở
  frontend, `#if` (parse lại nhánh đầu khi file có lỗi).
- Giai đoạn 2: suy kiểu `var x = <lời gọi>` qua kiểu trả về; `await` bỏ `Task<T>`/`ValueTask<T>`;
  `x.ToString()` là string; extension method (C8: namespace nhìn thấy, khớp kiểu `this` và kiểu
  đối số, kiểu nguyên thủy chỉ khớp đúng kiểu, `Enum`; đoán theo tên khi không biết kiểu
  receiver thì cạnh low); property có thân là node và truy cập `x.Name` thành CALLS (C2, C3);
  REFERENCES cho method group (đối số, `+=`/`-=`).

### Chưa làm (giai đoạn 2 và 3)

- Gọi qua interface tới các class cài đặt (C9): như Java, lời gọi trên kiểu interface nối tới
  method của interface, và method cài đặt nối tới nó qua OVERRIDES; impact/trace hiện không đi
  theo OVERRIDES nên chưa tới class cài đặt. Đổi cho cả Java và C# cùng lúc nếu làm.
- `cs_library` (kiểu trả về của BCL: LINQ, `List<T>`, `Dictionary`...) còn trống.
- `IClassFixture<T>`, đăng ký DI, `ProjectReference` (ưu tiên bản cùng project khi trùng tên đầy
  đủ: hiện dùng "nhiều thư mục đầu chung nhất" của `_TypeTable`), operator/event chưa thành cạnh
  khi dùng, truy cập property không qualifier (`Name` trong chính class).
- Đo hiệu năng trên một solution vài nghìn file `.cs`.

### Số đo trên tập tinh chỉnh (chỉ phần C#, Claude tự đo, chưa gán nhãn)

| | CleanArchitecture | Humanizer |
|---|---|---|
| File `.cs` | 110 | 735 |
| Thời gian (chỉ C#) | 0,2 s | 10,9 s |
| Node class / method / function | 122 / 259 / 0 | 1286 / 6807 / 27 |
| Lời gọi | 862 | 27 678 |
| resolved / ambiguous | 203 / 32 | 11 108 / 657 |
| external / unresolved_internal | 544 / 83 | 14 505 / 1 408 |
| CALLS high / medium / low | 125 / 41 / 72 | 5 082 / 2 387 / 1 516 |
| INHERITS / OVERRIDES / REFERENCES / IMPORTS | 24 / 6 / 22 / 72 | 140 / 303 / 95 / 235 |
| Bài test / USES_FIXTURE | 32 / 4 | 2 449 / 0 |

- Trên CleanArchitecture, trước khi có suy kiểu `var`, extension method và
  `Directory.Build.props`, unresolved là 178/862; sau là 83/862. Phần còn lại chủ yếu là receiver
  là tham số lambda, kiểu trả về generic (`FindAsync<TodoItem>()` trả `T`), và extension của thư
  viện ngoài trên receiver không biết kiểu (Shouldly `ShouldBe`, EF Core `UseSqlServer`).
- Ambiguous của CleanArchitecture chủ yếu là `TestApp.SendAsync(IRequest<T>)` với
  `SendAsync(IBaseRequest)`: đối số là class trong repo cài interface của MediatR, không phân biệt
  được. Của Humanizer chủ yếu là overload extension khác nhau ở tham số sau (`ToWords(int, ...)`)
  khi đối số không biết kiểu.
- External lớn vì gần như mọi file có `using System...` (implicit usings): tên kiểu không tìm
  thấy trong repo được coi là của namespace ngoài đó, như Java với `import x.*`.
- Kiểm tay vài chục cạnh resolved theo từng `via` (`star_import`, `extension`, `assigned`,
  `annotation`) đều đúng đích; đã sửa một ca sai trước khi đo (`builder.MapPut(pattern, handler)`
  trong chính extension `MapPut` từng nối vào chính nó; nay lọc theo kiểu đối số). Đây không phải
  số precision: chưa gán nhãn, chưa đo recall.

## Kiểm toán C# lần 1 (03/12/2026)

Báo cáo kiểm toán trên `7eaca1c` (1 Critical, 8 High, 10 Medium) được tái hiện bằng repo nhỏ tự
viết; mục nào tái hiện được đều đã sửa và có test trong `tests/unit/test_csharp_audit1.py` (16 test,
đều fail trên code cũ). Hai mục không tái hiện được (`using` trong `#region` rồi mới tới namespace;
tham số lambda không kiểu xoá kiểu biến cùng tên) vẫn được sửa phần liên quan (trải phẳng
`#if`/`#region`).

- **Critical**: file phải parse lại sau khi bỏ nhánh `#if` cắt tên từ dữ liệu gốc, lệch byte nên
  tên node thành rác (5 file của Humanizer). Nay dòng bị bỏ thành khoảng trắng cùng độ dài và
  tên cắt từ chính bản đã parse; `first_branch` bỏ qua `#...` trong chuỗi verbatim/raw và chú
  thích khối.
- **ID không còn trùng** (đổi ID so với bản trước):
  - kiểu generic mang số tham số kiểu theo metadata .NET: ``Result`1`` khác `Result` (tên hiển
    thị vẫn là `Result`);
  - method generic: `Resolve<T>()` khác `Resolve()`;
  - cài đặt interface tường minh: `MyList.IEnumerable.GetEnumerator()`, không gọi được qua
    kiểu của class, OVERRIDES chỉ tới method của interface đó, không bị coi là private;
  - conversion operator có kiểu đích: `explicit operator decimal(M)`;
  - local function cùng tên ở hai nhánh: `F(bool).G()` và `F(bool).G()#2`;
  - hai namespace trong một file có type trùng tên: type của namespace sau mang đoạn cuối
    namespace trong qualname (`V2.User`), tên đầy đủ không đổi.
- **Resolve**:
  - tên đầy đủ (`System.IO.File`, `MyApp.Config`) không bị ghép với `using`; namespace con
    tương đối (`Sub.Service` trong `MyApp`), `using static`/alias/`using` tương đối;
  - partial: kiểu field và kiểu cha resolve theo file khai báo trước khi gộp, lớp cha đứng đầu;
  - `x!`, `x?.M()`, `x?.Prop`; comment trước giá trị gán; câu lệnh top-level trong `#if`;
  - tên BCL (`Int32`, `System.String`...) như từ khoá; kiểu số của C# (`decimal`, `uint`...)
    và interface BCL của chúng trong bảng tương thích; `Object` là kiểu kém cụ thể nhất (áp cho
    cả Java: jsoup đổi 55 cạnh ambiguous low thành 19 cạnh, các nhóm đã kiểm đều đúng);
  - extension: `this Order` thắng `this T`; extension của interface trong repo không còn bị đoán
    cho receiver ngoài repo;
  - method `new` không cài đặt interface của lớp cha (trừ khi class khai báo lại interface);
  - primary constructor là node `<init>(...)`, có cạnh tới constructor lớp cha `: Base(x)`.
- **Project**: `Include`/`Remove` nhiều giá trị `A;B`, metadata dạng thẻ con, SDK ghép
  `Sdk.Web;...`, `Remove` trong props không gỡ `Include` của `.csproj`.
- **Khác**: tên chứa chữ `delegate` không bị xoá; điểm vào `csharp:main` chỉ cho method static
  `Main`/`<Main>$` (attribute giả gắn lúc dựng đồ thị); test dưới thư mục `fixtures` không tính.

Đo lại (chỉ phần C#): CleanArchitecture unresolved 83 -> 47 (885 lời gọi); Humanizer resolved
11 108 -> 12 234, CALLS high 5 189 -> 5 605, low 1 516 -> 1 348, OVERRIDES 303 -> 317 (số lời
gọi tăng 27 678 -> 29 123 vì các file trước đây ra tên rác nay được đọc đúng). 11 repo tinh chỉnh
Python/Java/TS: chỉ jsoup đổi như trên. PIPELINE_VERSION 18 -> 19.

## Giới hạn đã biết (dự kiến)

- Không chạy compiler hay MSBuild: không thấy code do source generator sinh, không biết symbol
  từ `#if` nào đang bật (đọc cả hai nhánh nếu grammar cho phép), không đọc
  `Directory.Build.props`.
- Overload resolution là gần đúng: không xử lý chuyển đổi ngầm do người dùng định nghĩa,
  suy kiểu generic phức tạp, `dynamic`.
- Lời gọi qua delegate, event, reflection, DI container không thành cạnh (trừ REFERENCES tới
  method group).
- Extension method của NuGet và BCL là external.
- Razor, `.csx`, Unity (C10).
- `async Task<T>`: kiểu trả về ghi là `T` vì lời gọi hầu như luôn được `await`; `var t = M();`
  không `await` cũng bị coi là `T`.
- Extension method trên receiver không biết kiểu là đoán theo tên (cạnh low); extension của
  thư viện ngoài không có trong repo nên không bao giờ thành cạnh.
- Ở file phải tiền xử lý `#if`, code trong nhánh `#elif`/`#else` không được phân tích.

## Câu hỏi cho người dùng

1. ~~Duyệt C1–C10~~: đã duyệt theo đề xuất ngày 03/12/2026.
2. ~~Có repo C# cá nhân nào dùng làm tập tinh chỉnh không?~~ Không có (03/12/2026). Tập
   tinh chỉnh gồm fixture tự viết và hai repo công khai bên dưới (người dùng đồng ý cùng ngày,
   commit ghi ở "Kết quả giai đoạn 0"). Hai repo này phải được loại khỏi danh sách đề cử tập
   kiểm tra.
   - `jasontaylordev/CleanArchitecture`: ASP.NET Core nhiều project, DI, interface, MediatR.
   - `Humanizr/Humanizer`: thư viện nhiều extension method và overload, test xUnit.
3. ~~Ai đề cử 4 repo tập kiểm tra~~: một nguồn độc lập (người dùng chọn ngày 03/12/2026),
   chỉ dựa trên metadata như tập Java. Người dùng tự gửi yêu cầu đề cử cho nguồn đó và chuyển
   kết quả lại; Claude không chọn hay sửa danh sách.

## Nguồn tham khảo

Sẽ đọc phần C# của codebase-memory-mcp và Graphify (nếu có) để học ý tưởng, ghi nguồn tại đây
và trong docstring; không chép code hay cấu trúc file.
