# Tập kiểm tra Go (**đã đóng băng**)

Chọn và chấm ngày 08/12/2026 (plan `docs/design/go-plan.md`). Người dùng yêu cầu Claude tự clone
repo để chấm, thay cho việc chờ nguồn độc lập đề cử. Từ đây không đổi repo hay commit; nếu buộc
phải đổi thì ghi lý do và ngày ở cuối file.

**Ai chọn và dựa vào đâu:** Claude chọn bằng một quy tắc cơ học trên metadata của GitHub API công
khai (kết quả tìm kiếm theo topic, số sao, dung lượng, cây Git để đếm file). Chưa mở mã nguồn của
repo nào trước khi đóng băng tool. Quy tắc được đặt sau khi đã thấy danh sách ứng viên theo số
sao (chưa thấy số file), và Claude biết zap, go-zero từ dữ liệu huấn luyện, nên đây không phải lựa
chọn mù hoàn toàn.

## Quy tắc chọn

Với mỗi nhóm trong plan, tìm `language:Go topic:<topic> archived:false fork:false`, xếp theo số
sao, lấy repo đầu tiên thoả: dung lượng ≤ 50 MB; 100–1.500 file `.go` (không tính `vendor/`,
`testdata/`); không phải repo tinh chỉnh (gin, node_exporter) hay repo đo hiệu năng (terraform).
Nhóm 4 cần thêm ≥ 10 file có hậu tố hệ điều hành.

| Nhóm | Topic | Bị loại trước nó |
|---|---|---|
| 1. Thư viện nhiều interface | `logging` | grafana/loki (572 MB), sirupsen/logrus (53 file) |
| 2. Dịch vụ web/RPC nhiều package | `microservices` | istio/istio (306 MB) |
| 3. CLI | `cli` | junegunn/fzf (91 file), jesseduffield/lazygit (166 MB) |
| 4. Test dày, file theo hệ điều hành | `monitoring` | netdata, grafana, prometheus (quá lớn), glanceapp/glance (53 file) |

## Repo và commit

| Nhóm | Repo | Commit | File `.go` | `_test.go` | Theo GOOS | `go.mod` |
|---|---|---|---|---|---|---|
| 1 | [uber-go/zap](https://github.com/uber-go/zap) | `4892335e05f14bce8a98a69a577fcf3844a42623` | 142 | 77 | 1 | 5 |
| 2 | [zeromicro/go-zero](https://github.com/zeromicro/go-zero) | `58353ec004a34d5efbf947b128719f3729f294e0` | 1.027 | 385 | 4 | 2 |
| 3 | [wagoodman/dive](https://github.com/wagoodman/dive) | `a998451ea66676a37ec7fe690e0256db0f839004` | 147 | 58 | 0 | 1 |
| 4 | [henrygd/beszel](https://github.com/henrygd/beszel) | `4c8b62b42ead4f6440a16eaca4c0d97d13ebf0a2` | 347 | 157 | 49 | 1 |

Số file lấy từ cây Git của GitHub tại commit trên. Mã nguồn tải về nằm ngoài repo.

## Phiên bản tool được chấm

Commit `7847053` (`feat(analysis): Go giai đoạn 2 ...`), `pipeline_version` 22. SHA-256 của mọi
file `.py` trong `backend/src/explorer/analysis/` (đổi CRLF thành LF, nối đường dẫn và nội dung
theo thứ tự tên) là `30a8b60e4cb681eed82e64ac42f82ffd5d2b686bf218384bc0993e6b288c1cd9`, 61 file.

## Quy tắc

- Không sửa resolver hay extractor Go dựa trên kết quả chạy trên 4 repo này. Lỗi tìm ra ở đây
  được ghi lại; muốn sửa thì sửa trên tập tinh chỉnh (gin, node_exporter, fixture), rồi chấm lại
  và ghi rõ là lần thứ hai.
- Gán nhãn theo mục "Đánh giá phải khách quan" trong `CLAUDE.md`.

## Kết quả chấm lần 1 (08/12/2026)

### Số đếm toàn repo

Chỉ tính file Go. Thời gian là lần chạy thứ hai của `python -m explorer.analysis` (không ghi DB);
go-zero có 1 file TS, beszel có 140 file TS và 1 file C#, thời gian và số cạnh của hai repo này
gồm cả các file đó.

| Repo | Thời gian | resolved | external | unresolved | trong đó `func_value` / `conversion` / `unknown_receiver` |
|---|---|---|---|---|---|
| zap | 0,9 s | 3.640 | 2.754 | 435 | 240 / 184 / 9 |
| go-zero | 7,6 s | 19.650 | 29.457 | 1.726 | 1.465 / 23 / 217 |
| dive | 0,9 s | 2.191 | 3.911 | 322 | 314 / 3 / 5 |
| beszel | 5,2 s | 6.921 | 21.419 | 1.043 | 804 / 67 / 162 |

| Repo | CALLS (high / medium) | OVERRIDES | REFERENCES | IMPORTS | INHERITS | USES_FIXTURE |
|---|---|---|---|---|---|---|
| zap | 2.538 (1.381 / 1.157) | 269 | 96 | 279 | 26 | 259 |
| go-zero | 13.828 (8.920 / 4.908) | 1.404 | 214 | 1.741 | 68 | 0 |
| dive | 1.643 (1.072 / 571) | 95 | 56 | 234 | 6 | 32 |
| beszel | 6.467 (4.733 / 1.734) | 38 | 338 | 1.147 | 15 | 524 |

### Cách chấm

- Mẫu: script ngoài repo (`dump_sample.py`), seed `20261208`. Mỗi repo 45 lời gọi: phần A 20 chọn
  đều trên mọi lời gọi Go; phần B1 10 cạnh có `via` high (`scope`, `import`, `self`); phần B2 10
  cạnh có `via` medium (`assigned`, `annotation`, `method_expr`, `build_variant`); phần C 5 lời
  gọi tool để `unresolved_internal`. Bỏ lời gọi mà cùng dòng có lời gọi khác cùng đoạn. Tổng 180.
- **Nhãn do Claude gán, không phải chuẩn độc lập.** Claude viết chính tool này nên biết cách nó
  đoán, và lúc lấy mẫu đã thấy số đếm tổng. Claude gán nhãn từ file chỉ có vị trí (file, dòng,
  cột, đoạn gọi), đã trộn thứ tự, không mở file dự đoán cho tới khi gán xong cả 180. Với phần B
  và C, việc lời gọi nằm trong mẫu đã ngầm cho biết loại kết quả của tool.
- Quy tắc nhãn viết trước khi gán: `internal <id>`, `conversion`, `external`, `dynamic` (gọi giá
  trị hàm), `nonode` (closure gán biến cục bộ, func literal gọi tại chỗ, type khai báo trong thân
  hàm). Receiver có kiểu tĩnh là interface trong repo thì đích là method của interface. Mỗi nhãn
  `internal`/`nonode` ghi dòng định nghĩa đã mở.
- Hàm có nhiều bản theo hệ điều hành: nhãn là các bản thật sự được biên dịch cùng file gọi (theo
  hậu tố tên file **và** `//go:build`).

### Kết quả

| Phần | n | Kết quả |
|---|---|---|
| A: mọi lời gọi | 80 | đúng 79; bỏ sót 1 |
| B1: cạnh `via` high | 40 | 40 đúng đích |
| B2: cạnh `via` medium | 40 | 39 đúng đích; thừa bản 1 |
| C: tool để unresolved | 20 | đúng 17 (dynamic 6, nonode 8, conversion 3); lẽ ra external 3 |

Bảng chéo phần A (nhãn → dự đoán): external → external 44; internal → resolved đúng đích 33;
internal → unresolved 1; conversion → unresolved 1; conversion → external 1. Phần A không có lời
gọi `dynamic` hay `nonode` nào.

- **Precision của cạnh CALLS**: 112/113 cạnh trong mẫu trỏ đúng đích, cạnh còn lại có đích đúng
  nhưng kèm một bản thừa. Theo `via`: `scope` 40, `assigned` 40, `import` 15, `annotation` 9,
  `self` 8, `build_variant` 1. Không có lời gọi ambiguous (tool không tạo ambiguous cho Go).
- **Recall (phần A)**: 33/34 lời gọi có đích là node trong repo được nối đúng. Cỡ mẫu nhỏ.
- **Tool không gọi sai external** trong mẫu: 45/45 lời gọi tool cho là external đều đúng
  (44 external, 1 conversion sang kiểu thư viện).

### Lỗi tìm thấy (ghi lại, không sửa trên tập này)

1. **Lời gọi hàm generic có đối số kiểu** `NewSet[string]()` (go-zero-30): tool coi là gọi giá trị
   hàm (`func_value`), bỏ sót cạnh tới `core/collection/set.go::NewSet`.
2. **Bản theo hệ điều hành chỉ phân biệt bằng `//go:build`** (beszel-01): file gọi
   `btrfs_linux_test.go` được nối tới cả `btrfs_linux.go` và `btrfs_unsupported.go`
   (`//go:build !linux`). `narrow_variants` chỉ đọc hậu tố tên file, chưa đọc build tag.
3. **Field hoặc method của kiểu ngoài lấy qua field nhúng hay field của kiểu ngoài** (3 lời gọi ở
   C): `hub.TestMailer.Messages()` với `TestHub` nhúng `*tests.TestApp` của pocketbase;
   `state.UI.Replace()` với `state *clio.State`. Tool để `unknown_receiver` thay vì external.

Chưa chấm cạnh OVERRIDES, REFERENCES, INHERITS, IMPORTS, USES_FIXTURE, nhận diện bài test và điểm
vào. Chưa đo recall theo từng loại `via`.

## Kết quả chấm lần 2 (08/12/2026, sau khi sửa 3 lỗi của lần 1)

### Phiên bản tool

Nhánh `feature/go-fixes` (tách từ `origin/main` ở `0411a1a`), `pipeline_version` 23. Tool được
đóng băng trước khi chạy lại trên tập này: SHA-256 theo cách tính ở trên là
`981942f3f3a40113013777b009078dee18f569a76110db86a5542899bfe6e825`, 61 file.

### Lần 2 không độc lập với lần 1

- Lỗi cần sửa lấy từ chính lần chấm 1 trên tập này. Code được sửa và kiểm trên fixture tự viết và
  tập tinh chỉnh (gin, node_exporter), không mở thêm code của 4 repo này, nhưng việc chọn sửa gì
  đã nhìn thấy lỗi của tập này. Lần 2 đo xem các lỗi đã biết có được sửa không; đây không phải
  ước lượng độc lập của tỷ lệ lỗi trên repo mới.
- Cùng mẫu (seed `20261208`), cùng 180 nhãn, không đổi nhãn nào. Lời gọi được tìm lại theo (file,
  dòng, cột); cả 180 đều tìm lại được.

### Kết quả

| Phần | n | Lần 1 | Lần 2 |
|---|---|---|---|
| A: mọi lời gọi | 80 | đúng 79; bỏ sót 1 | đúng 80 |
| B: cạnh tool resolve lần 1 | 80 | 79 đúng đích; thừa bản 1 | 80 đúng đích |
| C: tool để unresolved lần 1 | 20 | đúng 17; lẽ ra external 3 | đúng 19; lẽ ra external 1 |

- **Precision của cạnh CALLS**: 114/114 cạnh trong mẫu đúng đích (lần 1: 112/113 đúng, 1 thừa
  bản).
- **Recall phần A**: 34/34 (lần 1: 33/34).
- **Còn 1 lỗi** (dive-27, `state.UI.Replace()`): `state := app.(Stater).State()` với `Stater` là
  interface khai báo trong thân hàm. Type khai báo trong thân hàm chưa được hỗ trợ (giới hạn đã
  biết, dự kiến ở giai đoạn 3), nên kiểu của `state` không biết. Lần 1 ghi lỗi này chung với
  "field của kiểu ngoài"; nguyên nhân thật là type cục bộ.

### Số đếm toàn repo thay đổi

| Repo | CALLS | unresolved | external |
|---|---|---|---|
| zap | 2.538 → 2.538 | 435 → 433 | 2.754 → 2.754 |
| go-zero | 13.828 → 13.961 | 1.732 → 1.521 | 29.468 → 29.468 |
| dive | 1.643 → 1.643 | 322 → 322 | 3.924 → 3.924 |
| beszel | 6.467 → 6.418 | 2.881 → 2.729 | 25.084 → 25.236 |

Số của go-zero và beszel ở bảng này lấy từ `python -m explorer.analysis`, gồm cả file TS và C#
của hai repo (khác bảng số đếm ở lần 1, chỉ tính file Go). beszel mất 49 cạnh CALLS: cạnh từ
file chỉ biên dịch cho một hệ điều hành sang bản bị `//go:build` loại trừ. Chưa kiểm từng cạnh
trong số này.
