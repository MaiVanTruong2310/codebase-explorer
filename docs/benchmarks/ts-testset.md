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

Giai đoạn 3 thêm hai repo công khai, người dùng chốt ngày 01/12/2026. Claude đề cử dựa trên
metadata GitHub API (ngôn ngữ, số file, `package.json`, file workspace), chưa mở mã nguồn trước
khi chốt; Claude biết các dự án này từ dữ liệu huấn luyện.

| Nhóm | Repo | Commit | File TS/JS |
|---|---|---|---|
| CommonJS | [fastify/fastify](https://github.com/fastify/fastify) | `a319fa2dfcfa03452a555c621afb867634946b23` | 289 (`.js` 265) |
| Monorepo pnpm | [changesets/changesets](https://github.com/changesets/changesets) | `e7b07117723c9c24568a48a35638aa582958315e` | 169 (`.ts` 167), 25 `package.json` |

Ứng viên đã xem metadata nhưng không chọn: koa (91 file, gần express của tập kiểm tra), mocha
(dự phòng), trpc (1.499 file, quá lớn để xem từng lời gọi), honojs/middleware.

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

## Kết quả chấm lần 2 (2026-12-01, sau giai đoạn 3)

### Phiên bản tool

Nhánh `feature/ts-phase3` (tách từ `origin/main` ở `d4781ab`), `pipeline_version` 9. Tool được
đóng băng trước khi chạy trên tập kiểm tra: SHA-256 của mọi file `.py` trong
`backend/src/explorer/analysis/` (đổi CRLF thành LF, nối đường dẫn và nội dung theo thứ tự tên)
là `019746b1d7c78b205965a9ae6afce16964e6acea036eb546302bc69c9e66eed4`, 47 file.

### Lần 2 không độc lập với lần 1

- **Loại lỗi cần sửa lấy từ chính lần chấm 1** trên tập này (plan giai đoạn 3 viết từ danh sách
  lỗi ở trên). Code được viết và tinh chỉnh trên tập tinh chỉnh (fastify, changesets,
  `frontend/`), không mở code của 4 repo này, nhưng việc chọn sửa gì đã nhìn thấy lỗi của tập
  này. Vì vậy lần 2 đo xem các lỗi đã biết có được sửa không; đây không phải ước lượng độc lập
  của tỷ lệ lỗi trên repo mới.
- Cùng mẫu (seed `20261201`, `20261202`), cùng nhãn. 6 nhãn `nonode` được đổi thành `internal`
  theo quy tắc đặt tên của T11, viết trước khi chạy tool mới (`paths.home.getHref`,
  `DropdownMenuItem`, `app.enable`, `app.enabled`, `app.use`, `exports.normalizeType`); 4 nhãn
  `nonode` giữ nguyên (store zustand, `app[method]` trong vòng lặp). Nhãn vẫn do Claude gán.
- Lời gọi trong mẫu được tìm lại theo (file, dòng, chuỗi gọi); cả 200 đều tìm lại được.

### Số đếm toàn repo

| Repo | Thời gian | resolved | external | unresolved | trong đó `external_chain` / `builtin` | CALLS | OVERRIDES |
|---|---|---|---|---|---|---|---|
| date-fns | 4,4 s | 8.895 (lần 1: 8.068) | 19.128 | 2.199 (7.259) | 4.249 / 822 | 2.760 | 22 |
| bulletproof-react | 1,0 s | 1.588 (1.120) | 2.484 | 1.161 (2.177) | 494 / 51 | 1.272 | 0 |
| nestjs-boilerplate | 0,4 s | 268 (268) | 1.313 | 223 (633) | 372 / 36 | 201 | 0 |
| express | 0,6 s | 1.108 (309) | 7.277 | 3.279 (7.493) | 3.310 / 55 | 207 | 0 |

Thời gian là lần chạy thứ hai của `python -m explorer.analysis` (không ghi DB). Ghi DB qua
`scan_repo` trên date-fns: 13,4 s lần đầu, 10,1 s khi quét lại (4.615 node, 8.850 cạnh), xem
`core-public-repos.md`.

Phần lớn lời gọi rời khỏi `unresolved` sang external được suy ra (`external_chain`, `builtin`),
không phải cạnh mới. express còn 2.680 `unknown_receiver`, chủ yếu `app.get()`, `request(app)`
trên `app = express()` (kết quả của lời gọi vào repo vẫn là không biết).

### Kết quả

| Phần | n | Lần 1 (nhãn mới) | Lần 2 |
|---|---|---|---|
| A: mọi lời gọi | 80 | đúng 53 (49 + 4 dynamic); lẽ ra external 20; bỏ sót 6; nonode 1 | đúng 75 (71 + 4 dynamic); lẽ ra external 3; bỏ sót 1; nonode 1 |
| B: cạnh tool resolve lần 1 | 80 | 80 đúng đích | 80 đúng đích |
| C: tool để unresolved lần 1 | 20 | lẽ ra external 14; nonode 3; bỏ sót 2; dynamic 1 | đúng 9 và dynamic 1; lẽ ra external 6; nonode 2; bỏ sót 1; **external sai 1** |
| D: `assigned`/`annotation` | 20 | 20 đúng đích | 20 đúng đích |

- **Precision của cạnh CALLS**: 124/124 cạnh trong mẫu đúng đích (lần 1: 118/118).
- **Recall phần A** (đích có node, theo nhãn mới): 23/24 (lần 1: 18/24).
- **Lời gọi external bị để unresolved**: 9/100 lời gọi của phần A và C (lần 1: 34/100). Còn lại:
  receiver là giá trị trả về của hàm trong repo hoặc phần tử của chuỗi (`firstCharacter.match()`,
  `result.getTime()`, `parsedDate.toISOString()`), tham số không chú thích kiểu (`input.trim()`),
  hàm cục bộ là setter của `useState` (`setIsOpen`), chuỗi gọi trên tham số
  (`page.getByRole().click()`), `fn.bind()`.
- **Lỗi mới, external sai: 1** (id 106, phần C): `result.current.addNotification()` với `result =
  renderHook(() => useNotifications())`. `external_chain` coi kết quả của `renderHook` (thư viện)
  là external, nhưng `addNotification` là hàm của store zustand trong repo. Đúng loại sai đã ghi
  trước trong giới hạn của T9.
- **Còn bỏ sót 2** (express, id 42 và 177): `app.enable()`, `app.use()` với `app = express()`.
  Node `app.enable`, `app.use` đã có, nhưng kiểu của kết quả `express()` chưa suy được.

Chưa chấm cạnh OVERRIDES, REFERENCES, IMPORTS, điểm vào `package:export`, và chưa có mẫu cho
import workspace (`@date-fns/tz`) trên tập này.
