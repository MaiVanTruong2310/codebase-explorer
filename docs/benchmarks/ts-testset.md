# Tập kiểm tra TypeScript/JavaScript (**đã đóng băng**)

Đề cử ngày 30/11/2026 (plan `docs/design/typescript-javascript-plan.md`, giai đoạn 0). Người
dùng chốt cả 4 repo và commit dưới đây ngày 30/11/2026, không thay repo nào. Từ đây không đổi
repo hay commit; nếu buộc phải đổi thì ghi lý do và ngày ở cuối file.

**Ai đề cử và dựa vào đâu:** Claude đề cử, dựa trên metadata từ GitHub API công khai (ngôn ngữ
chính, trạng thái archived, commit HEAD, danh sách cây Git để đếm file). Chưa mở mã nguồn của
repo nào. Tuy vậy Claude đã biết các dự án này từ dữ liệu huấn luyện (ví dụ express dùng
CommonJS, date-fns có nhiều file index re-export), nên đây không phải lựa chọn mù hoàn toàn.
Nếu cần độc lập hơn, người dùng hoặc một nguồn khác có thể thay repo trước khi chốt.

## Repo và commit

| Nhóm | Repo | Commit (HEAD lúc đề cử) | File TS/JS | Ghi chú metadata |
|---|---|---|---|---|
| Thư viện TS thuần, nhiều re-export | [date-fns/date-fns](https://github.com/date-fns/date-fns) | `a9739fb3e5384a810e90d7376446f6d84ecc5029` | 1.795 (`.ts` 1.746) | Có file cấu hình workspace ở gốc |
| Ứng dụng React (Vite và Next.js) | [alan2207/bulletproof-react](https://github.com/alan2207/bulletproof-react) | `9506629ed003a561c6627735480cce4994244bb4` | 440 (`.tsx` 244, `.ts` 171) | Nhiều app trong một repo, mỗi app có thể có tsconfig riêng |
| Backend NestJS (decorator, class, DI) | [brocoders/nestjs-boilerplate](https://github.com/brocoders/nestjs-boilerplate) | `9620f159eefe38f47747d02ab162852367c5472c` | 190 (`.ts` 184) | Một package |
| Thư viện JS CommonJS | [expressjs/express](https://github.com/expressjs/express) | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 142 (`.js`) | Test viết bằng Mocha |

Số file lấy từ cây Git tại commit trên, không tính `node_modules/` và file `.d.ts` (date-fns
có 7 file, bulletproof-react có 7 file `.d.ts`). Đây không phải số do tool quét.

Ứng viên đã xem metadata nhưng không chọn: `vercel/commerce` (đã archived, chỉ 66 file) và
`nextjs/saas-starter` (41 file, quá nhỏ).

## Tập tinh chỉnh

`frontend/` của repo này (124 file: `.tsx` 89, `.ts` 22, `.mjs` 13), và một repo JS/TS cá nhân
do người dùng chọn (chưa có).

## Quy tắc

- Không mở code hay chạy tool trên 4 repo này để sửa extractor hoặc resolver TS/JS. Lỗi tìm ra
  khi chấm thì ghi lại, sửa trên tập tinh chỉnh hoặc fixture, rồi chấm lại và ghi rõ là lần
  thứ hai.
- Phiên bản tool được chấm phải ghi commit và `pipeline_version` trước khi gán nhãn.
- Monorepo/workspace (quyết định T7) chưa hỗ trợ ở giai đoạn 1–2, nên import giữa các package
  trong date-fns và bulletproof-react (nếu có) sẽ là external. Báo số này riêng, không coi là
  lỗi resolver.

## Kết quả chấm lần 1 (2026-12-01)

### Phiên bản tool

Commit `b4e444d` (`feat(analysis): infer TS/JS receiver types, interface calls, references
(phase 2)`), `pipeline_version` 8. Lúc chấm, checkout là `main` ở `09b3aab`; mã trong
`backend/src/explorer/analysis/` giống hệt `b4e444d` (đã kiểm bằng `git diff`).

### Số đếm toàn repo

Thời gian là lần chạy thứ hai của `python -m explorer.analysis` (chỉ phân tích trong bộ nhớ,
không ghi DB).

| Repo | File (TS/JS) | Thời gian | resolved | external | unresolved | ambiguous |
|---|---|---|---|---|---|---|
| date-fns | 1.778 (1.731 / 47) | 5,1 s | 8.068 | 14.895 | 7.259 | 0 |
| bulletproof-react | 440 (415 / 25) | 1,1 s | 1.120 | 1.936 | 2.177 | 0 |
| nestjs-boilerplate | 190 (184 / 6) | 0,5 s | 268 | 903 | 633 | 0 |
| express | 142 (0 / 142) | 0,6 s | 309 | 3.862 | 7.493 | 0 |

Lý do unresolved lớn nhất: `unknown_receiver` (date-fns 6.939, bulletproof-react 1.172,
nestjs-boilerplate 580, express 6.137). Riêng express có `not_callable` 679 và `unknown_export`
159, vì repo dùng CommonJS (`module.exports`), chưa hỗ trợ. bulletproof-react có
`value_export` 685 (component bọc `React.forwardRef`, store zustand, object `paths`).

### Cách chấm

- Mẫu: script ngoài repo (`sample.py`), seed `20261201`. Mỗi repo 45 lời gọi: phần A 20 chọn đều
  trên mọi lời gọi (ước lượng recall và tỷ lệ phân loại), phần B 20 trong số tool resolve
  (precision của cạnh), phần C 5 trong số tool để `unresolved_internal`. Bỏ lời gọi mà cùng dòng
  có lời gọi khác cùng tên. Tổng 180.
- Phần D (thêm sau khi thấy phần B gần như không có lời gọi của giai đoạn 2): 10 lời gọi `via =
  "assigned"` của date-fns và 10 `via = "annotation"` của nestjs-boilerplate, seed `20261202`.
- **Nhãn do Claude gán, không phải chuẩn độc lập.** Claude viết chính tool này nên biết cách nó
  đoán; lúc lấy mẫu đã thấy số đếm tổng. Claude gán nhãn từ file chỉ có vị trí (file, dòng, tên
  được gọi), đã trộn thứ tự, không mở file dự đoán cho tới khi gán xong. Với phần B, C và D,
  việc lời gọi nằm trong mẫu đã ngầm cho biết loại kết quả của tool.
- Quy tắc nhãn viết trước khi gán: `internal <id>` (đích có node), `nonode` (code trong repo
  nhưng không có node theo thiết kế: method của object literal, hàm bọc `forwardRef`,
  `exports.x = function`, `app.use = function`), `external`, `dynamic` (gọi tham số hoặc callback,
  method trên tham số không biết kiểu). Mỗi nhãn `internal`/`nonode` ghi dòng định nghĩa đã mở.
  Receiver có kiểu khai báo là class trong repo thì đích là method của class đó, giống Java.

### Kết quả

| Phần | n | Kết quả |
|---|---|---|
| B: cạnh tool resolve | 80 | **80 đúng đích** (import 38, scope 30, jsx 7, annotation 3, self 2) |
| D: cạnh `assigned`/`annotation` | 20 | **20 đúng đích** |
| A: mọi lời gọi | 80 | tool đúng 49; `unresolved` mà thật là external 20; `unresolved` mà thật là code không có node 5; `unresolved` đúng là `dynamic` 4; bỏ sót cạnh có node 2 |
| C: tool để unresolved | 20 | thật là external 14, code không có node 5, `dynamic` 1 |

Bảng chéo phần A (dự đoán -> nhãn): external -> external 31; resolved -> internal (đúng đích) 18;
unresolved -> external 20; unresolved -> nonode 5; unresolved -> dynamic 4; unresolved ->
internal 2.

- **Precision của cạnh CALLS**: 118/118 cạnh trong mẫu (B, D và 18 cạnh của A) trỏ đúng đích. Với
  cỡ mẫu này, khoảng tin cậy 95% của tỷ lệ cạnh sai là dưới khoảng 2,5% (quy tắc 3/n). Không có
  lời gọi ambiguous nào để chấm.
- **Recall (phần A)**: 18/20 lời gọi có đích là node trong repo được nối đúng. Nếu tính cả code
  trong repo không có node thì 18/25. Cỡ mẫu nhỏ: 20 và 25.
- **Tool không bao giờ gọi sai external** trong mẫu (31/31 external của phần A là external thật),
  nhưng để `unresolved_internal` cho 34 lời gọi thật sự là external (20 ở A, 14 ở C). Đây là loại
  sai nhiều nhất: số `unresolved_internal` trong thống kê phóng đại phần "code trong repo chưa
  nối được".

### Lỗi và giới hạn tìm thấy (ghi lại, không sửa trên tập này)

34 lời gọi "lẽ ra external" chia theo nguyên nhân:

1. **Receiver là kết quả trực tiếp của lời gọi ra ngoài** (`expect(x).toBe()`,
  `request(app).post().send()`, `page.getByRole().click()`, `z.null().default()`): 18.
2. **Biến gán từ kết quả lời gọi ra ngoài** (`const test = request(app).post(...)`,
  `const [isOpen, setIsOpen] = React.useState()`, `configService = app.get(...)`): 5.
3. **Receiver có kiểu builtin**: chuỗi, số, `new URL()`, `new Intl.DateTimeFormat()`,
  `new Date().getTime()`, `fn.bind()`, và `Date` trả về từ hàm trong repo (`result.getTime()` với
  `result = constructFrom(...)`): 10.
4. **Lời gọi generic** (xem "Lời gọi generic" bên dưới): 1.

Các lỗi khác:

3. **Code không có node** (10 lời gọi ở A và C): method của object literal và store zustand
  (`paths.home.getHref()`, `addNotification`), component bọc `React.forwardRef` (T8), hàm CommonJS
  `exports.normalizeType = function`, method gán `app.use = function` của express.
4. **CommonJS**: `require('../')` tới `index.js` có `module.exports = require('./lib/express')`
  thành `not_callable` (2 lời gọi bỏ sót ở express).
5. **Lời gọi generic** `this.jwtService.verifyAsync<T>(...)`: extractor mất cả đường dẫn lẫn tên
  (callee rỗng). Lỗi của extractor, chưa có trong giới hạn đã biết.
6. **Workspace** (T7): test của date-fns import `@date-fns/tz` và `@date-fns/utc` (package trong
  cùng repo) thành external. Không có lời gọi loại này trong mẫu, nên chưa đo được tỷ lệ.
7. Phần D tập trung: 10 lời gọi `assigned` đều trong `pkgs/tz/src/date/tests.ts` (cùng mẫu
  `const date = new TZDate(...)`), nên chỉ cho biết resolver đúng với mẫu này.

Chưa đo recall theo từng loại `via`, chưa chấm cạnh REFERENCES, INHERITS, IMPORTS, và chưa chấm
bài test ảo hay điểm vào.
