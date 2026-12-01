# TypeScript và JavaScript (plan)

Trạng thái: **giai đoạn 1 (PR #24) và 2 (PR #26) đã merge; giai đoạn 3 (T9–T13, duyệt
01/12/2026) xong phần code và đã chấm tập kiểm tra lần 2** (kết quả trong
`docs/benchmarks/ts-testset.md`), xem mục "Kết quả giai đoạn 3". Ngày viết: 30/11/2026.

Mục tiêu: thêm một họ ngôn ngữ mới, gọi là `typescript`. Họ này nhận `.ts .tsx .mts .cts` và
`.js .jsx .mjs .cjs`, cài `Language` trong `analysis/languages/base.py` giống `python.py` và
`java.py`, rồi ghi vào `GraphBuilder` chung. Các truy vấn trong `store/queries/` không phải
đổi gì: chúng chỉ đọc node, cạnh và `nodes.is_test`.

Ý tưởng lấy từ codebase-memory-mcp và Graphify bản mã nguồn mở được ghi ở cuối tài liệu, mục
"Nguồn tham khảo". Mọi cài đặt sẽ tự viết theo mô hình dữ liệu của dự án này.

## Quyết định cần duyệt

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| T1 | TS và JS là một họ hay hai? | **Một họ** (một `Language`, một index định nghĩa), vì TS import JS và ngược lại. Mỗi file vẫn ghi ngôn ngữ riêng (`typescript` hoặc `javascript`) để thống kê `files_by_language`. |
| T2 | Grammar | `tree-sitter-typescript` (grammar `typescript` cho `.ts .mts .cts`, `tsx` cho `.tsx`) và `tree-sitter-javascript` cho `.js .jsx .mjs .cjs`. Không parse `.tsx` bằng grammar `typescript`, vì grammar đó làm rơi lời gọi nằm trong JSX. |
| T3 | `.d.ts` | **Bỏ qua ở giai đoạn 1.** File khai báo không có thân hàm, nên chỉ thêm node mà không có lời gọi. |
| T4 | JSX `<Comp />` | Cạnh **`CALLS`**, `via = "jsx"`, để impact, tests-for và trace đi qua component. Không thêm loại cạnh mới. Thẻ chữ thường (`<div>`) bỏ qua. |
| T5 | Bài test Jest/Vitest/Mocha/Playwright là callback ẩn danh | Mỗi lời gọi `it/test` trong file test thành **một node test ảo** (xem mục "Nhận diện bài test"). |
| T6 | Đoán theo tên cho lời gọi method không biết receiver (`x.save()`) | **Không đoán** ở giai đoạn 1, giống Java. Trong JS các tên `get`, `map`, `then`, `on`... trùng rất nhiều, nên đoán theo tên sẽ tạo nhiều cạnh sai. Lời gọi thành `unresolved_internal` với `reason = "unknown_receiver"`. |
| T7 | Monorepo (`package.json` workspaces) | **Giai đoạn 3.** Giai đoạn 1 coi import không tương đối và không khớp alias tsconfig là external. |
| T8 | Hàm bọc (`const X = memo(() => ...)`, `forwardRef`, `observer`) | Câu hỏi mở. Đề xuất: giai đoạn 1 chỉ nhận `const X = <arrow hoặc function>`. Dạng bọc ghi vào giới hạn đã biết, đo số lượng trên tập tinh chỉnh rồi mới quyết định. |

## Thư viện

- Cần hai gói `tree-sitter-typescript` và `tree-sitter-javascript`. Grammar tree-sitter thuộc
  diện đã được duyệt, nhưng vẫn phải sửa cả `pyproject.toml` và `requirements*.txt`.
- **Phải kiểm tra ABI trước.** Dự án đang dùng `tree-sitter 0.26.0`, còn Graphify ghim
  `tree-sitter<0.26` vì lệch ABI. Bước 0 là cài thử hai gói, parse một file mỗi loại
  (`.ts`, `.tsx`, `.js`) và ghi phiên bản chạy được vào tài liệu này.
- Đọc `tsconfig.json` cần chấp nhận JSONC (chú thích `//`, `/* */`, dấu phẩy thừa). Tự viết
  một hàm bỏ chú thích và dấu phẩy thừa trước khi gọi `json.loads`, không thêm thư viện.
- Frontend: thêm `@codemirror/lang-javascript` (có hỗ trợ TS và JSX) cho `CodeView.tsx`.

## Bố cục mã

```
analysis/languages/typescript.py        # TypeScriptLanguage: contribute(), thêm node và cạnh
analysis/parsing/typescript/
    model.py                             # TsFile, TsDef, TsCall, TsImport, TsExport (dataclass)
    extractor.py                         # duyệt cây tree-sitter -> TsFile
    tests.py                             # nhận diện describe/it/test -> node test ảo
analysis/resolve/ts_modules.py           # specifier -> file: đuôi, index, tsconfig paths/baseUrl
analysis/resolve/ts_resolver.py          # TsIndex (định nghĩa, export, re-export) và TsResolver
analysis/test_detection.py               # thêm is_ts_test_file()
```

Kiểu nội bộ dùng dataclass ngay từ đầu, không dùng tuple `(kind, ref, via)` như resolver
Python.

## Discover

- Đuôi nhận: `.ts .tsx .mts .cts .js .jsx .mjs .cjs`, trừ `.d.ts`, `.d.mts`, `.d.cts` (T3).
- `skip_dirs` riêng: `dist`, `build`, `.next`, `.nuxt`, `.output`, `coverage`, `.turbo`,
  `.svelte-kit`, `storybook-static`. `node_modules` đã có trong `SKIP_DIRS` chung.
- Bỏ file `*.min.js` và `*.bundle.js`. File sinh ra khác vẫn có thể lọt vào; ghi vào giới hạn
  đã biết, không đoán bằng độ dài dòng.
- Giới hạn kích thước và số file dùng chung với các ngôn ngữ khác (`discover/limits.py`).

## Node và ID

ID giữ đúng quy ước hiện có: `<file>::<tên trong file>`, không chứa số dòng.

| Cú pháp | Loại node | qualname |
|---|---|---|
| `class A`, `abstract class A`, `class` được export | CLASS | `A` |
| `interface I`, `enum E` | CLASS (giống Java, quyết định D2) | `I`, `E` |
| `function f()`, `export function f()`, `function*` | FUNCTION | `f` |
| `const f = () => {}`, `const f = function () {}` (cấp module) | FUNCTION | `f` |
| method, getter, setter, `constructor` trong class | METHOD | `A.m`, `A.constructor` |
| field là arrow function: `handle = () => {}` | METHOD | `A.handle` |
| hàm có tên lồng trong hàm | FUNCTION | `outer.inner` |
| `export default function () {}` hoặc `export default class {}` không tên | FUNCTION/CLASS | `default` |
| `it("...")`/`test("...")` trong file test | FUNCTION, `is_test` | xem mục test |

Không tạo node cho: `type X = ...`, `namespace`/`module` (thân của nó coi như phạm vi module,
qualname có tiền tố tên namespace), callback ẩn danh, method của object literal
(`export const api = { get() {} }`, xem giới hạn đã biết).

Lời gọi trong callback ẩn danh được gán cho phạm vi có tên gần nhất bao quanh nó: hàm, method,
node test ảo, hoặc file nếu ở cấp module. Decorator (`@Controller`, `@Get` của NestJS và
Angular) được ghi vào `decorators`, giống annotation Java.

Trùng ID (overload signature, khai báo hai lần) giữ định nghĩa đầu tiên có thân hàm.

## Bảng import và export của mỗi file

**Import, ghi thành binding `tên cục bộ -> (specifier, tên được export)`:**

- `import x from "m"` → `default`
- `import { a, b as c } from "m"` → `a`, và `c` trỏ tới `b`
- `import * as ns from "m"` → cả module
- `import type ...` → giống import thường, nhưng chỉ tạo cạnh IMPORTS, không dùng để resolve
  lời gọi
- `import x = require("m")`, `const x = require("m")`, `const { a, b } = require("m")`
- `import("m")` với chuỗi cố định → chỉ tạo cạnh IMPORTS (lazy route, `React.lazy`)

**Export:**

- `export function/class/const/let/enum/interface` và `export default <tên>`
- `export { a, b as c }`, `export { x } from "m"`, `export * from "m"`,
  `export * as ns from "m"`
- `export type * from "m"` không có trong grammar; tiền xử lý thành `export * from` giống cách
  Graphify làm, hoặc ghi vào giới hạn nếu thấy rủi ro.
- CommonJS: `module.exports = <tên>` và `exports.a = <tên>` (giai đoạn 3).

Re-export được theo vết tới file định nghĩa thật, có chống vòng lặp và giới hạn độ sâu (8).

## Resolve module (`ts_modules.py`)

Thứ tự, dừng ở bước đầu tiên tìm ra file trong repo:

1. **URL hoặc builtin** (`node:fs`, `fs`, `https://...`): external.
2. **Đường dẫn tương đối** (`./`, `../`): thử đúng tên, rồi thêm đuôi
   `.ts .tsx .mts .cts .js .jsx .mjs .cjs`, rồi `/index.<đuôi>`. Specifier có đuôi `.js`
   nhưng file thật là `.ts` hoặc `.tsx` (quy ước ESM của TS) được chấp nhận.
3. **Alias tsconfig/jsconfig**: lấy `tsconfig.json` hoặc `jsconfig.json` ở thư mục cha gần
   nhất của file đang xét; đọc `compilerOptions.paths` (một dấu `*`), rồi `baseUrl`. Theo
   `extends` nếu đó là đường dẫn tương đối trong repo, tối đa 5 cấp. Không đọc `extends` trỏ
   vào package (`@tsconfig/...`). Không đọc alias của Vite hay Webpack.
4. Còn lại là **external** (`via = "import_external"`). Ở giai đoạn 3, tên khớp `name` của
   một `package.json` trong repo sẽ trỏ tới entry của package đó.

Không đọc gì trong `node_modules`.

## Resolve lời gọi (`ts_resolver.py`)

Mỗi lời gọi ra một `Resolution` như hai ngôn ngữ kia. `via` mới được thêm vào
`confidence.py`.

| Thứ tự | Trường hợp | `via` | Mức |
|---|---|---|---|
| 1 | Tên được khai báo trong phạm vi từ vựng (hàm lồng, hàm cùng file) | `scope` | high |
| 2 | Tên là binding import, theo vết export và re-export tới định nghĩa | `import` | high |
| 3 | `ns.f()` với `ns` là `import * as ns` | `import` | high |
| 4 | `this.m()` trong class: tìm trong class rồi lên lớp cha trong repo | `self` | high |
| 5 | `super.m()`, `super(...)` | `super` | high |
| 6 | `new A()` | `scope`/`import` | high; trỏ tới `A.constructor` nếu có, không thì tới node CLASS |
| 7 | `<Comp />` (T4) | `jsx` | high nếu `Comp` tìm qua scope/import |
| 8 | `x.m()` với `x = new A()` trong cùng phạm vi | `assigned` | medium |
| 9 | `x.m()` với `x: A` (tham số, field `private repo: Repo`, `this.repo.m()`) | `annotation` | medium |
| 10 | Gọi tới binding import external, `console.log`, `Promise.all`, method của builtin | `import_external`, `builtin` | không tạo cạnh |
| 11 | Còn lại | | `unresolved_internal`, có `reason` |

Mức của `assigned` và `annotation` để medium, giống quyết định D4 của Java: chỉ nâng khi có
số đo trên tập kiểm tra.

Kiểu nhận ở bước 9 phải là tên class hoặc interface trong repo. `any`, `unknown`, `object`,
tham số generic, union, intersection, kiểu từ thư viện, hoặc tên không tìm thấy đều trả "không
biết", không gán external. Gọi qua interface: nếu có đúng một class trong repo `implements`
interface đó thì cạnh trỏ tới method của class ấy, `via = "interface"`, mức medium; nhiều hơn
một class thì là `ambiguous`, áp dụng quy tắc hơn 5 ứng viên thành `refs`.

Không resolve: optional chaining trên kiểu không biết, `obj[name]()`, `call/apply/bind`, gọi
qua prop và tham số callback. Các trường hợp này gán `dynamic` khi gán nhãn, theo quy tắc gán
nhãn của dự án.

## Cạnh khác

- **IMPORTS**: file → file cho mỗi specifier resolve được trong repo, gồm import, re-export,
  `require` và `import()` cố định. Không trỏ vào file barrel: nếu tên được re-export, cạnh
  IMPORTS vẫn chỉ tới barrel (đúng như mã nguồn viết); `file_neighbors` đã gộp cạnh gọi nên
  vẫn thấy file thật.
- **INHERITS**: `class A extends B`, `class A implements I`, `interface I extends J`, khi lớp
  cha nằm trong repo.
- **REFERENCES**: tên hàm truyền làm đối số (`arr.map(fmt)`, `useEffect(load)`,
  `setTimeout(tick)`) và giá trị thuộc tính JSX (`onClick={handle}`), chỉ khi tìm qua scope hoặc
  import. Trong React mẫu này rất phổ biến, nên có thể đếm số liệu riêng.
- **OVERRIDES**: giai đoạn 3, cùng cách so tên method như Java nhưng không so chữ ký (TS không
  có overload thật).

## Nhận diện bài test

- **File test**: `*.test.*`, `*.spec.*`, `*_test.*` (với các đuôi của họ này), hoặc nằm trong
  thư mục `__tests__/`, `e2e/`, `cypress/`.
- **Node test ảo** (T5): trong file test, mỗi lời gọi `it`, `test`, kèm biến thể `.only`,
  `.skip`, `.each(...)`, `.concurrent`, `test.step` của Playwright. Đối số đầu là chuỗi cố định
  hoặc template literal không có biểu thức. Qualname là tiêu đề các `describe` bao ngoài và
  tiêu đề của `it`, nối bằng ` > `. Dấu `::` trong tiêu đề đổi thành `:`. Nếu trùng thì thêm
  `#2`, `#3` theo thứ tự xuất hiện. Node có `is_test = true`, cha là file.
- Lời gọi trong callback của `it/test` gán cho node test ảo. Lời gọi trong `beforeEach`,
  `beforeAll`, `afterEach`, `afterAll` gán cho một node `<file>::<describe> > beforeEach`
  (không phải test), và mỗi test trong cùng `describe` có cạnh `USES_FIXTURE` tới node hook
  đó. Nhờ vậy tests-for đi qua phần chuẩn bị dữ liệu, giống fixture pytest.
- Tiêu đề động (`it(\`${name}\`)`, `it(title)`) thì đặt qualname là `test@<thứ tự>`; ghi vào
  giới hạn đã biết là ID loại này có thể đổi khi chèn test mới.
- Không cần import `describe/it`: Jest và Vitest có globals. Cũng không kiểm tra framework là
  gì.

## Điểm vào (dead code)

Hàm có caller bằng 0 nhưng có thể được framework gọi, dùng làm gợi ý giống
`entry_points.py`:

- `export default` trong file theo quy ước Next.js (`app/**/page|layout|route|loading|error.*`,
  `pages/**`) và các hàm `GET/POST/...` được export trong `route.*`.
- Decorator của NestJS và Angular (`Controller`, `Get`, `Post`, `Injectable`, `Component`...),
  danh sách giữ trong `entry_points.py` như annotation Java.
- Mọi thứ được export từ entry trong `package.json` (`main`, `module`, `exports`): đây là API
  của thư viện. Giai đoạn 3, cùng lúc với T7.

## Thay đổi ngoài backend

- `graph.py`: hằng số `TYPESCRIPT = "typescript"`, `JAVASCRIPT = "javascript"`; tăng
  `PIPELINE_VERSION` lên 7, vì cùng mã nguồn sẽ ra đồ thị khác (thêm file và node mới).
- `frontend/src/api/languages.ts`: thêm nhãn cho hai khóa mới.
- `frontend/src/features/function-panel/CodeView.tsx`: dùng `javascript({ typescript, jsx })`
  theo đuôi file.
- Landing và trang giá: chỉ ghi "hỗ trợ TypeScript/JavaScript" khi giai đoạn 2 xong và đã có
  số đo trên tập kiểm tra; trước đó ghi "Sắp có".

## Đánh giá

Theo nguyên tắc "Đánh giá phải khách quan" trong `CLAUDE.md`:

- **Tập tinh chỉnh**: `frontend/` của chính repo này (React + TS, có alias tsconfig nếu có), và
  một repo cá nhân JS/TS do người dùng chọn.
- **Tập kiểm tra**: 4 repo công khai, chốt commit và ghi vào `docs/benchmarks/ts-testset.md`
  **trước khi** viết resolver, rồi đóng băng phiên bản tool trước khi chấm. Bốn nhóm đề xuất:
  thư viện TS thuần có nhiều re-export, ứng dụng React/Next.js, backend NestJS (decorator,
  class, DI), thư viện JS CommonJS. Repo nên do người dùng hoặc một nguồn độc lập đề cử chỉ
  dựa trên metadata, giống tập Java.
- **Số báo cáo**: lời gọi theo `kind`, `via`, `reason`; tỷ lệ lời gọi JSX; số cạnh mỗi loại;
  số node test ảo; thời gian phân tích. Kèm số xấu và giới hạn của cách chấm. Chưa đo recall
  thì phải ghi rõ.
- **Hiệu năng**: đo trên một repo TS lớn (vài nghìn file) và ghi vào
  `docs/benchmarks/core-public-repos.md` trước khi coi là xong.

## Giai đoạn

| Giai đoạn | Nội dung | Xong khi |
|---|---|---|
| 0 | Cài thử grammar trên `tree-sitter 0.26`, chốt tập kiểm tra | Ghi phiên bản chạy được; `ts-testset.md` đã commit |
| 1 | Discover, node, import/export, resolve module (tương đối + tsconfig), lời gọi bước 1–7 và 10, JSX, IMPORTS, INHERITS, node test ảo, frontend highlight | Unit test cho từng mục; chạy được trên tập tinh chỉnh; `ruff`, `mypy` sạch |
| 2 | Suy kiểu receiver (bước 8–9), gọi qua interface, REFERENCES, điểm vào Next.js/NestJS | Số đo trên tập tinh chỉnh; đóng băng tool rồi chấm tập kiểm tra |
| 3 | Workspace và `package.json` (T7), CommonJS `module.exports`, OVERRIDES, hàm bọc (T8) nếu số đo cho thấy cần | Chấm lại, ghi rõ là lần thứ hai |

## Kết quả giai đoạn 0 (30/11/2026)

- **Phiên bản chạy được**: `tree-sitter 0.26.0` với `tree-sitter-typescript 0.23.2` (ABI 14,
  có grammar `typescript` và `tsx`) và `tree-sitter-javascript 0.25.0` (ABI 15). Cả hai giấy
  phép MIT. Đã ghi vào `pyproject.toml` và `requirements.txt`.
- **Mẫu tự viết**: parse không lỗi với generic, decorator, `satisfies`, `enum`,
  `export * as`, `import x = require()`, `export =`, JSX có lời gọi trong thuộc tính và con,
  `<Item.Row />`, CommonJS `require`/`module.exports`, `import()` động, `describe/it`.
- **`export type * from`**: grammar báo lỗi, đúng như dự đoán. Giữ cách tiền xử lý trong mục
  "Bảng import và export".
- **Parse `.tsx` bằng grammar `typescript`** cho ra lỗi, xác nhận quyết định T2.
- **Chạy trên `frontend/`** (124 file: `.tsx` 89, `.ts` 22, `.mjs` 13): 7 file có lỗi parse, và
  cả 7 đều do dấu `&` trần trong văn bản JSX hoặc trong chuỗi thuộc tính (`Thành viên & gói`,
  `?plan=enterprise&topic=...`). Grammar JS 0.25.0 cũng lỗi giống vậy. Thử thay `&` bằng
  `&amp;` trong bộ nhớ thì hết lỗi. So số lời gọi và thẻ JSX trước và sau khi thay: 706 nút, chỉ
  1 nút bị mất vì lỗi. Quyết định: không tiền xử lý ở giai đoạn 1, file vẫn được đánh dấu
  `has_error`, và ghi vào giới hạn đã biết. Nếu tập tinh chỉnh khác cho thấy mất nhiều hơn thì
  xem lại.
- Script spike nằm ngoài repo (thư mục tạm), không commit.

## Kết quả giai đoạn 1 (30/11/2026)

Code: `parsing/typescript/` (`model.py`, `extractor.py`, `tests.py`), `resolve/ts_modules.py`,
`resolve/ts_resolver.py`, `languages/typescript.py`, `test_detection.is_ts_test_file`. Test:
`tests/unit/test_typescript.py`. `PIPELINE_VERSION` lên 7. Frontend: `CodeView.tsx` tô màu
TS/JS bằng `@codemirror/lang-javascript`, `languages.ts` có nhãn hai khóa mới.

Khác hoặc thêm so với thiết kế ở trên:

- **Hàm có tên lồng trong hàm** gồm cả `const f = () => {}` trong thân hàm (handler của
  component React), không chỉ `function f() {}`. Lý do: cùng quy tắc với hàm lồng của Python.
- **Binding tính lúc trích xuất**: mỗi hàm là một frame (tên định nghĩa, tên giá trị, import).
  Tên gọi là biến hoặc tham số (`cb()`, `setOpen()`) thành `reason = "local_value"`, không đi
  tìm định nghĩa cùng tên ở cấp module. Khối `{}`/`if`/`for` không tạo frame riêng.
- **Tên toàn cục** (không khai báo, không import: `console`, `fetch`, `expect`): external,
  `via = "global"`, không giữ danh sách builtin. Repo JS kiểu script (khai báo toàn cục chia
  qua nhiều file, không dùng module) sẽ bị tính sai thành external.
- **Lớp cha ngoài repo**: `this.m()` không tìm thấy trong class mà class có lớp cha ngoài repo
  (`extends React.Component`) là external, `via = "inherited_external"`.
- **Lý do mới**: `value_export` (tên trỏ tới giá trị không phải hàm: store zustand
  `create(...)`, object literal, HOC — đếm được cho T8), `unknown_export`, `missing_module`,
  `not_callable`, `unknown_method`.
- **`test.step`** của Playwright không thành node riêng: lời gọi trong bước thuộc về bài test
  bao ngoài, để tests-for không bị cắt.
- **File test** nhận thêm `*-spec.*` (NestJS `app.e2e-spec.ts`) và `*.cy.*` (Cypress).
- **tsconfig** đọc mọi file `tsconfig*.json`, `jsconfig*.json` (để theo `extends` tới
  `tsconfig.base.json`). Discover có thêm `is_config` cho việc này; file cấu hình không tính vào
  giới hạn số file.
- **Điểm vào**: `entry_decorator_for` trả None cho TS/JS ở giai đoạn này, để không áp quy tắc
  decorator của Python.

Chạy trên tập tinh chỉnh `frontend/` (124 file, 3,5 giây, chưa phải số đo hiệu năng):

| Lời gọi | Số |
|---|---|
| resolved | 2.622 (jsx 1.215, import 735, scope 601, self 71) |
| external | 1.898 (import_external 1.064, global 831, inherited_external 3) |
| unresolved_internal | 4.154 (unknown_receiver 3.106, local_value 750, value_export 296, missing_module 2) |

Cạnh: CALLS 1.330 (đều high), IMPORTS 554, INHERITS 3; 17 bài test ảo. Chưa gán nhãn, nên
chưa có số đúng/sai. `unknown_receiver` lớn vì không suy kiểu receiver (T6, giai đoạn 2); phần
lớn là method của biến cục bộ (`page.goto` trong script e2e, `arr.map`, `event.preventDefault`).
`value_export` chủ yếu là store zustand (`useAuthStore()`), object API (`api.graph()`,
`authApi.me()`) và `toast.*`.

Việc còn lại trước khi coi giai đoạn 1 là xong: chạy trên repo cá nhân của tập tinh chỉnh (người
dùng chưa chọn), và test integration với DB.

## Kết quả giai đoạn 2 (30/11/2026)

Code: kiểu receiver trong `parsing/typescript/extractor.py` (`type_text`, frame có `types`,
`TsDef.fields`), `TsResolver._typed` và `_interface` trong `resolve/ts_resolver.py`,
REFERENCES và `next_entries` trong `languages/typescript.py`, `ts_entry_decorator` trong
`entry_points.py`. Test: `tests/unit/test_typescript_types.py`. `PIPELINE_VERSION` lên 8.

Khác hoặc thêm so với thiết kế ở trên:

- **Kiểu từ package ngoài là external** (`via = "import_external"`), không phải "không biết"
  như dòng ở mục "Resolve lời gọi". Lý do: gọi method trên `Repository<User>` của typeorm hay
  `FormEvent` của React chắc chắn ra ngoài repo; để là unresolved sẽ làm số `unresolved` phình
  sai. Tên không tìm thấy (`T`, `Map`, `HTMLElement`, `type X = ...`) vẫn là "không biết".
- **Union với `null`/`undefined`** (`repo?: Repo | null`) được coi là kiểu còn lại. Union nhiều
  kiểu khác vẫn là "không biết".
- **`x as A`, `x satisfies A`** cho kiểu `annotation`; `await new A()` cho `assigned`.
- **Field**: field có chú thích kiểu, field khởi tạo bằng `new`, và tham số constructor có
  `private/public/protected/readonly` (DI của NestJS). Tìm cả field của lớp cha trong repo.
- **Interface**: chỉ tính class ghi `implements` trực tiếp; class implements interface con, và
  class khớp cấu trúc mà không ghi `implements`, bị bỏ sót. Không có class nào: `reason =
  "no_implementation"`.
- **REFERENCES** nhận thêm `this.m` (`setTimeout(this.tick)`, `onClick={this.go}`), ngoài tên
  tìm qua scope và import. Chỉ tạo cạnh khi đích là hàm hoặc method, không tính class.
- **Điểm vào Next.js** được ghi vào `decorators` của node dưới dạng decorator giả `next:<loại>`
  (`next:page`, `next:route`, `next:pages`, `next:middleware`), vì truy vấn chỉ biết
  `(path, decorators)`. Giao diện sẽ hiện chuỗi này như một decorator. Chỉ áp dụng trong thư mục
  có `next.config.*`.
- **Điểm vào decorator** là danh sách cho phép (NestJS, Angular, hook entity TypeORM), khác Java
  là danh sách loại trừ: decorator TS lạ (`@ApiProperty`, `@IsString`) thường chỉ gắn thông tin.

Đo trên tập tinh chỉnh `frontend/` (128 file ở commit hiện tại; chạy bản giai đoạn 1 và giai
đoạn 2 trên cùng mã nguồn):

| | Giai đoạn 1 | Giai đoạn 2 |
|---|---|---|
| resolved | 2.709 | 2.712 (thêm `assigned` 3) |
| external | 1.914 | 1.956 (`import_external` +42) |
| unresolved_internal | 4.252 | 4.207 (`unknown_receiver` 3.143 -> 3.098) |

45 lời gọi đổi kết quả: 42 chuyển từ `unknown_receiver` sang external (biến có kiểu từ package
ngoài, chủ yếu `event.preventDefault()` với `FormEvent` của React và method của Cytoscape `cy`);
3 chuyển sang resolved `assigned` trong `tests/e2e/cdp-harness.mjs`, đã mở code xác nhận cả 3
đúng (biến gán bằng `new CdpConnection(...)`/`new PageSession(...)`, method nằm trong đúng class).
Không có `annotation` và `interface` nào trên `frontend/`: code React ở đây gần như không có
class, biến cục bộ ít chú thích kiểu, phần lớn `unknown_receiver` là kết quả của lời gọi khác
(`arr.filter(...).map(...)`) hoặc biến không chú thích. Cạnh REFERENCES: 84. Hiệu quả của giai
đoạn 2 vì vậy chưa đo được trên tập tinh chỉnh hiện có; repo NestJS hoặc code có class sẽ cho số
khác. Repo cá nhân thứ hai của tập tinh chỉnh vẫn chưa có.

## Kế hoạch giai đoạn 3 (viết 01/12/2026, người dùng duyệt theo đề xuất cùng ngày)

Lấy từ kết quả chấm lần 1. Tóm tắt: cạnh tool vẽ ra đều đúng trong mẫu (118/118), nhưng
`unresolved_internal` bị phóng đại: 34/100 lời gọi unresolved trong mẫu (phần A và C) thật ra
là external, 10/100 là code trong repo không có node. Vì vậy giai đoạn 3 ưu tiên phân loại đúng
hơn là thêm cạnh, rồi mới tới CommonJS, workspace và OVERRIDES như dự kiến ban đầu.

### Quyết định cần duyệt

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| T9 | Receiver là kết quả lời gọi ra ngoài (`expect(x).toBe()`, `request(app).post().send()`), hoặc biến gán từ kết quả đó (`const test = request(app)`) | External, `via = "external_chain"`, giống Java. Là **ước lượng**: kết quả của thư viện có thể là object của repo (callback, plugin), nên ghi vào `limitations` và đếm riêng. Kết quả của lời gọi vào repo vẫn là "không biết". |
| T10 | Receiver có kiểu builtin | External, `via = "builtin"`, khi kiểu là chuỗi, số, boolean, mảng (literal hoặc chú thích `string`, `number[]`...) hoặc `new` của constructor toàn cục trong danh sách cố định (`Date`, `URL`, `Map`, `Set`, `RegExp`, `Promise`, `Error`, `Intl.*`...) và tên đó không bị repo khai báo lại. Không suy kiểu trả về của hàm trong repo (để sau). |
| T11 | Node cho code chưa có node | (a) Hàm bọc trong danh sách cho phép: `memo`, `forwardRef`, `observer`, `useCallback` (kèm tiền tố `React.`): `const X = memo(() => ...)` thành FUNCTION `X` với thân là hàm bên trong (trả lời T8). (b) Thuộc tính là hàm của object literal gán cho `const` cấp module, lồng tối đa 3 cấp: FUNCTION `api.get`, `paths.home.getHref`; `api.get()` resolve qua scope/import. (c) CommonJS: `exports.f = function`, `module.exports = f`, `module.exports = { f, g }`, `module.exports.f = ...`; `require()` resolve tới các export này. (d) Gán hàm cho thuộc tính của object cấp module (`app.use = function use()`): FUNCTION `app.use`. Store zustand `create((set) => ({...}))` chưa làm. |
| T12 | Workspace (T7) | Đọc `package.json` của mọi package trong repo (qua `is_config`). Import khớp `name` thì trỏ tới entry: `exports["."]`, `module`, `main`; nếu entry nằm trong thư mục build chưa quét (`dist/`, `lib/`) thì thử file nguồn tương ứng (`src/index.ts`, đổi `.js` thành `.ts`). Không đọc `node_modules`. Export từ entry của package được tính là điểm vào (API của thư viện). |
| T13 | OVERRIDES | Method -> method cùng tên của lớp cha hoặc interface trong repo (không so chữ ký), để impact và trace đi qua lời gọi tới interface như Java. |

### Việc làm, theo thứ tự

1. **Sửa lỗi lời gọi generic** `x.m<T>()` (extractor mất tên), thêm fixture.
2. **T9, T10**: ghi gốc của chuỗi lời gọi trong extractor (`expect(...)` là global) và "nguồn"
   của biến cục bộ (gán từ lời gọi external, literal, `new` builtin), resolver trả external với
   `via` mới. Thêm `via` vào `calls_by_via`, ghi limitations.
3. **T11** (a)-(d): node mới, resolve `obj.f()` qua scope/import, CommonJS `require`. Tăng
   `PIPELINE_VERSION`.
4. **T12**: `package.json`, workspace, điểm vào là export của package.
5. **T13**: cạnh OVERRIDES cho TS/JS; kiểm `impact`/`trace` với `follow_overrides`.
6. **Đo và chấm lại**: số trước/sau trên tập tinh chỉnh (liệt kê lời gọi đổi kết quả), đo ghi DB
   (`scan_repo`) trên date-fns vào `docs/benchmarks/core-public-repos.md`, rồi đóng băng tool và
   chấm lại tập kiểm tra **lần thứ hai** với đúng mẫu cũ (seed `20261201`, `20261202`). Nhãn
   `nonode` của lần 1 được đổi sang node mới theo quy tắc đã ghi, không gán lại theo dự đoán.
7. **Landing và trang giá**: giai đoạn 2 đã có số đo trên tập kiểm tra, nên có thể ghi "hỗ trợ
   TypeScript/JavaScript" kèm giới hạn (CommonJS, workspace chưa có). Việc này độc lập, làm khi
   được bảo.

### Tập tinh chỉnh cho giai đoạn 3

`frontend/` không có CommonJS và workspace, nên không đủ để tinh chỉnh bước 3 và 4. Cần thêm
một repo CommonJS và một monorepo (pnpm/yarn/npm workspaces), khác 4 repo của tập kiểm tra.
Người dùng chọn, hoặc Claude đề cử chỉ dựa trên metadata như lần trước. Không sửa tool dựa trên
4 repo của tập kiểm tra (express là CommonJS, date-fns là monorepo).

### Xong khi

Unit test cho từng mục; số trước/sau trên tập tinh chỉnh; chấm lại tập kiểm tra lần thứ hai và
báo cả số xấu; `ruff`, `mypy` sạch; `PIPELINE_VERSION` tăng.

## Kết quả giai đoạn 3 (01/12/2026)

Làm đủ bước 1–6 của kế hoạch trên nhánh `feature/ts-phase3`; bước 7 (landing) chưa làm.

- **Lời gọi generic**: grammar parse `await a.m<T>()` và `!a.m<T>()` thành lời gọi có hàm là cả
  `await a.m`; extractor bỏ toán tử đó (`_unwrap_generic_callee`).
- **T9, T10**: `TsCall.recv_root` giữ lời gọi gốc của chuỗi (kể cả qua biến gán từ lời gọi);
  resolver trả `external_chain` khi gốc là external. `type_text` nhận `string`, mảng, literal;
  `builtin` khi kiểu nằm trong `BUILTIN_TYPES` và không bị repo khai báo (`type X`, class,
  import). `require(...)` không được coi là gốc.
- **T11**: dạng mới `F_OBJECT` (không thành node) và `TsDef.prop`, `aliases`; export đặc biệt
  `MODULE_EXPORTS` cho `module.exports = X`, `exports = module.exports = X`, `export = X`.
  `require("./m")` là giá trị `module.exports`; file vừa có `module.exports = f` vừa có
  `exports.x = ...` giữ cả hai (`callable_value`). `X.prototype.m = function` là METHOD `X.m`, có
  `this` là `X`. Thêm theo Node: `require("..")` tới thư mục có `package.json` dùng entry của nó
  (tìm ra trên fastify, 1.212 lời gọi).
- **T12**: `package.json` là file cấu hình; `exports` (chuỗi, điều kiện, mẫu `./*`), `module`,
  `main`, rồi `src/` thay cho thư mục build. Export của entry package không `private` có
  decorator giả `package:export` (dead code không liệt kê).
- **T13**: OVERRIDES method -> method cùng tên của lớp cha gần nhất trong repo. Không có cạnh
  tới interface hay method `abstract` vì chúng không có node; lời gọi qua interface vẫn nối thẳng
  tới class implements như giai đoạn 2.

Số trên tập tinh chỉnh (lời gọi, trước -> sau; `python -m explorer.analysis`):

| Repo | resolved | unresolved | external | CALLS | Ghi chú |
|---|---|---|---|---|---|
| fastify | 435 -> 2.741 | 28.823 -> 23.805 | 4.548 -> 7.260 | 314 -> 2.174 | CommonJS, `require("..")`, prototype |
| changesets | 1.598 -> 2.135 | 2.705 -> 836 | 4.480 -> 5.812 | 1.355 -> 1.850 | 534 import workspace thành cạnh |
| `frontend/` | 2.983 -> 3.202 | 4.528 -> 3.357 | 2.132 -> 3.084 | 1.543 -> 1.840 | object `api`, `toast`; `useCallback` |

Kiểm bằng mắt trên tập tinh chỉnh (Claude đọc dòng gọi và dòng đích): 24 cạnh mới chọn ngẫu
nhiên đều đúng đích; 36 lời gọi `external_chain` và 30 lời gọi `builtin` chọn ngẫu nhiên đều
đúng là external, trừ `useBloomStore.getState().show()` (hàm của store zustand trong repo, đúng
giới hạn đã ghi của T9). Đây không phải chấm độc lập. fastify còn 21.531 `unknown_receiver`,
phần lớn là method trên tham số `t` của test và trên `fastify = Fastify()` (kết quả của lời gọi
vào repo). Chấm lại tập kiểm tra: `docs/benchmarks/ts-testset.md`, mục "Kết quả chấm lần 2".

## Giới hạn đã biết (sẽ trả trong `limitations` nếu ảnh hưởng truy vấn)

- Grammar báo lỗi parse khi có dấu `&` trần trong văn bản JSX hoặc chuỗi thuộc tính, dù React
  chấp nhận. Trên `frontend/`, lỗi này làm mất 1/706 lời gọi và thẻ JSX.

- Không có bộ kiểm tra kiểu: không suy kiểu trả về qua chuỗi lời gọi, không hiểu generic,
  overload signature, declaration merging, kiểu điều kiện.
- Object literal chỉ có node cho thuộc tính là hàm khi object được gán cho biến cấp module
  (giai đoạn 3); object trong hàm, object trả về từ hàm (`create((set) => ({...}))` của
  zustand) và thuộc tính có tên tính toán (`app[method] = ...`) chưa có node.
- Component bọc bởi HOC dạng `connect(...)(Comp)` và `export default memo(Comp)` (đối số là
  tên, không phải hàm) chưa có node riêng; `memo`, `forwardRef`, `observer`, `useCallback` bọc
  trực tiếp một hàm thì có (giai đoạn 3).
- `external_chain` là ước lượng: thư viện có thể trả về object của repo (`renderHook(() =>
  useStore())`, plugin, callback), khi đó lời gọi bị tính là external dù đích ở trong repo. Kết
  quả của lời gọi vào repo (`const app = express(); app.use()`) vẫn là không biết.
- `this` trong `obj.f = function` và method của object literal được coi là chính `obj`; sai khi
  hàm được gọi qua `call`/`apply` hoặc gán sang object khác.
- OVERRIDES chỉ nối method của class tới method cùng tên của lớp cha (không so tham số); method
  của interface và method `abstract` không có node nên không có cạnh tới chúng.
- Workspace: không đọc `imports` (`#x`) của `package.json`; entry nằm trong thư mục build mà
  không có file nguồn cùng tên dưới `src/` thì là `missing_module`.
- `.d.ts`, file `.vue` và `.svelte`, alias của Vite/Webpack, `extends` tsconfig trỏ vào package
  chưa hỗ trợ.
- Mã sinh ra (`generated/`, client OpenAPI) vẫn có thể được quét nếu không nằm trong thư mục bị
  bỏ qua.
- ID của node test ảo phụ thuộc tiêu đề; đổi tiêu đề là xóa + thêm trong `scan_changes`.
- `this` trong `function` lồng trong method được coi là không biết.
- Tên che nhau giữa hai khối `{}` trong cùng một hàm có thể bị tính sai (khối không tạo frame).
- File `.d.ts` vẫn được discover đọc và tính vào giới hạn số file, chỉ bị bỏ ở bước phân tích.
- Không suy kiểu trả về (`const u = await svc.find(); u.save()`), kiểu phần tử của mảng, kiểu
  của tham số callback (`items.map(i => i.run())`), và kiểu qua destructuring.
- Method trừu tượng (`abstract save()`) không có node, nên lời gọi qua kiểu lớp cha trừu tượng
  thành `unknown_method`; chưa nối tới lớp con như gọi qua interface.
- `unresolved_internal` vẫn gồm lời gọi thật ra là external khi receiver là tham số không chú
  thích kiểu hoặc giá trị trả về của hàm trong repo (`firstCharacter.match()` với
  `firstCharacter = str[0]`): 9/100 lời gọi unresolved trong mẫu chấm lần 2 (lần 1: 34/100).

## Nguồn tham khảo

Đọc bản tải về để học ý tưởng, không sao chép mã (bản tải về nằm ngoài repo):

- **codebase-memory-mcp** (MIT), commit `d5e39e5`: bảng đuôi file (`src/discover/language.c`);
  thứ tự thử đuôi và `index` khi resolve, đọc `paths`/`baseUrl` theo thư mục cha gần nhất
  (`src/pipeline/path_alias.h`, `pass_pkgmap.c`); nhận file `.test/.spec` và
  `describe/it/test` (`pass_tests.c`); đặt tên arrow function theo `variable_declarator`
  (`extract_defs.c`); route Next.js App Router (`extract_nextjs.c`). Không áp dụng: tầng suy
  kiểu kiểu tsserver và JSDoc (`lsp/ts_lsp.c`), vì quá lớn so với giai đoạn này.
- **Graphify mã nguồn mở** (Apache-2.0), commit `5d962d2`: parse `.tsx` bằng grammar TSX để
  không mất lời gọi trong JSX; coi `<Comp />` như lời gọi; bước sau cùng nối symbol qua
  re-export; viết lại `export type * from`; phân biệt cạnh có import chứng minh và cạnh suy
  đoán. Không áp dụng: điểm tin cậy dạng số và bước dùng model.

Khi bắt đầu code, thêm mục tương ứng vào `docs/reference-codebase-memory-mcp.md` và
`docs/reference-graphify.md`, và ghi nguồn trong docstring của từng module.
