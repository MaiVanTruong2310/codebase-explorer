# Spike tuần 1: tree-sitter

Mục tiêu: kiểm chứng tree-sitter đủ nhanh trên repo Python thật trước khi xây đường ống `analysis/` của backend. Spike đo thời gian, bộ nhớ, tỷ lệ file lỗi parse, số lượng phần tử trích xuất được và tỷ lệ phân loại cạnh gọi hàm (resolve theo tên).

Chấm độ chính xác của cạnh gọi hàm bằng nhãn thủ công được tách riêng sang [ACCURACY.md](ACCURACY.md) (`accuracy.py`) và để làm sau, không thuộc core.

## Chuẩn thư mục: `repos/<tên>/`

Mọi repo test, dù là repo công khai, repo riêng của bạn hay thư mục có sẵn trên máy, đều là **một thư mục con** trong `repos/`:

```
spike/week1-treesitter/
├── measure.py                  CLI: fetch | run
├── accuracy.py                 CLI: sample | score (chấm độ chính xác, làm sau)
├── tsspike/                    extract (tree-sitter), resolve, sources, analyze, report
├── tests/                      pytest
├── repos.manifest.json         repo công khai ghim theo commit (commit vào git)
├── repos.local.example.json    mẫu cho repo riêng (commit vào git)
├── repos.local.json            repo riêng của bạn (KHÔNG commit, có thể không có)
├── repos/<tên>/                repo test (không commit)
└── results/                    kết quả (chỉ summary-public.md được chia sẻ)
```

`run` (và `accuracy.py sample`) chỉ làm việc với `repos/` (hoặc `--repo-path` để chạy tạm trên một thư mục bất kỳ). Không có đường code riêng cho từng loại repo.

## Đưa repo vào `repos/`

**Cách 1: tự thả vào.** Clone, copy hay giải nén vào `repos/<tên>/` là xong, không cần khai báo gì thêm:

```
git clone git@github.com:my-org/my-repo.git spike/week1-treesitter/repos/my-repo
```

**Cách 2: `fetch` từ manifest.** `fetch` đọc `repos.manifest.json` (dùng chung) và `repos.local.json` (riêng bạn, cùng định dạng). Mỗi mục gồm:

| Trường | Ý nghĩa |
|---|---|
| `name` | tên thư mục trong `repos/` (chữ, số, `.`, `_`, `-`) |
| `url` hoặc `path` | `url`: `git clone --depth 1`; `path`: sao chép thư mục (bỏ `.git`, `venv`, `.venv`, `node_modules`, `__pycache__`). `path` tương đối được tính từ thư mục chứa file manifest |
| `commit` | tùy chọn; nếu có thì checkout đúng commit đó |
| `optional` | `true` thì thiếu nguồn hay clone lỗi cũng bỏ qua, không báo lỗi |

Để tạo manifest riêng, copy `repos.local.example.json` thành `repos.local.json` rồi sửa. Repo đã có trong `repos/` sẽ được bỏ qua.

`fetch` dùng git sẵn có của máy, nên repo riêng tư đi qua SSH key hoặc credential helper của bạn. Công cụ đặt `GIT_TERMINAL_PROMPT=0` nên git không bao giờ hỏi mật khẩu, không lưu và không in token (phần `user:token@` trong URL bị che khi in). Đừng nhúng token vào URL trong manifest.

Manifest chung hiện có 4 repo công khai, ghim theo commit HEAD ngày 2026-10-26: `pallets/flask`, `fastapi/fastapi` (`tiangolo/fastapi` đã chuyển sang đây), `psf/requests`, `django/django`.

## Chạy

Dùng Python trong `backend/.venv`. Các lệnh dưới đây chạy từ thư mục `spike/week1-treesitter/`. Trên Linux, thay `..\..\backend\.venv\Scripts\python` bằng `../../backend/.venv/bin/python`.

```
..\..\backend\.venv\Scripts\python measure.py fetch                       # tùy chọn
..\..\backend\.venv\Scripts\python measure.py fetch --repo flask          # chỉ một repo
..\..\backend\.venv\Scripts\python measure.py run                         # mọi repo trong repos/
..\..\backend\.venv\Scripts\python measure.py run --repo flask --repo django
..\..\backend\.venv\Scripts\python measure.py run --no-tracemalloc        # đo thời gian sạch hơn
..\..\backend\.venv\Scripts\python measure.py run --repo-path D:\code\x   # chạy tạm, không vào summary-public
..\..\backend\.venv\Scripts\python -m pytest tests -q
```

Tùy chọn chung (đặt trước tên lệnh): `--repos-dir`, `--results-dir`, `--manifest`, `--local-manifest`.

### Kết quả

| File | Nội dung | Chia sẻ? |
|---|---|---|
| `results/<repo>.json` | số đo chi tiết của một repo | không (dữ liệu cục bộ) |
| `results/summary.md` | bảng so sánh mọi repo đã chạy | không (có thể chứa tên repo riêng) |
| `results/summary-public.md` | chỉ các repo có trong `repos.manifest.json`, chạy từ `repos/` | **có** |

JSON và summary chỉ chứa số liệu, đường dẫn tương đối và tên hàm/module, không chứa mã nguồn và không chứa đường dẫn tuyệt đối.

## Ý nghĩa các số đo

**Quy mô**: số file `.py`, tổng số dòng, số file không phải `.py` và 10 đuôi phổ biến nhất (cho biết repo đa ngôn ngữ đến đâu). Bỏ qua `.git`, `venv`, `.venv`, `node_modules`, `__pycache__`, `site-packages`, `build`, `dist`. File `.py` lớn hơn `--max-file-bytes` (mặc định 5 MB) bị bỏ qua và được đếm riêng. File không phải UTF-8 vẫn được parse (tree-sitter làm việc trên byte) và được đếm ở `non_utf8_files`.

**Hiệu năng**:
- `parse_*`: chỉ tính `parser.parse` (phía C), gồm tổng, p50, p95, max mỗi file và số file mỗi giây.
- `read_total_s`: thời gian đọc file. Lần chạy đầu sau khi clone có thể rất lớn vì cache đĩa còn nguội và antivirus quét file mới. Hãy chạy lại để có số ổn định.
- `extract_total_s`, `resolve_total_s`: phần Python của spike (duyệt cây, resolve). `wall_total_s` là tổng cả quá trình.
- `tracemalloc_peak_mb`: đỉnh bộ nhớ Python. **Không đếm bộ nhớ phía C** của tree-sitter. tracemalloc làm phần Python chậm đi nhiều lần, nên khi đo thời gian hãy dùng `--no-tracemalloc`.
- `rss_peak_mb`: chỉ có khi cài `psutil` (không bắt buộc). Đây là RSS lớn nhất lấy mẫu sau mỗi file, tính cho cả tiến trình.

**Lỗi**: số file có `root_node.has_error`, tỷ lệ phần trăm và 20 file đầu tiên.

**Trích xuất**: số class, hàm (gồm hàm lồng), method (`def` nằm ngay trong thân class), câu lệnh import và số tên được import, lời gọi hàm, biến cấp module (tên duy nhất được gán ở cấp module), tham số, biến cục bộ (tên duy nhất được gán trong hàm qua `=`, `+=`, `for`, `with ... as`, `except ... as`, `:=`, `def` lồng; trừ tham số và tên khai báo `global`/`nonlocal`).

**Cạnh gọi hàm**: mỗi lời gọi được xếp vào một trong 4 loại:

| Loại | Ý nghĩa |
|---|---|
| `resolved` | đúng 1 ứng viên định nghĩa trong repo |
| `ambiguous` | nhiều ứng viên cùng tên (`ambiguous_avg_candidates` = số ứng viên trung bình) |
| `unresolved_internal` | không tìm được định nghĩa trong repo, hoặc không thể biết |
| `external` | thư viện ngoài hoặc builtin |

JSON còn có thêm:
- `via`: lời gọi được resolve theo đường nào.
- `unresolved_reasons`: `no_definition`, `unknown_attribute` (tiền tố có định nghĩa nhưng thuộc tính không phải `def`, ví dụ `Article.objects.create`), `unknown_receiver`, `local_variable` (gọi biến hoặc tham số), `dynamic_callee` (`f()()`, `x[0]()`).
- `top_unresolved_names`, `top_external_roots`: các tên hay gặp nhất.

**Tỷ lệ resolved không phải độ chính xác.** Độ chính xác cần nhãn thủ công, xem [ACCURACY.md](ACCURACY.md).

## Cách resolve (heuristic theo tên)

Thứ tự thử cho mỗi lời gọi:

1. `self.m()` / `cls.m()` (theo tham số đầu của method): tìm `m` trong class rồi lần theo các lớp cha theo DFS. Nếu không thấy nhưng class có lớp cha ngoài repo thì xếp vào `external` (`inherited_external`). `super().m()` làm tương tự nhưng bỏ qua chính class đó.
2. Tên định nghĩa trong phạm vi bao quanh: hàm lồng, rồi cấp module (`scope`). Giống Python, phạm vi class không nhìn thấy được từ bên trong method.
3. Tên được import (`import`): đổi thành tên đầy đủ, kể cả import tương đối, rồi tìm module trong repo. Module được khớp theo tên chính xác, hoặc theo hậu tố để hỗ trợ repo có thư mục gốc lồng (`src/app/x.py` được import là `app.x`). Tên module của stdlib không bao giờ khớp hậu tố. Công cụ đi theo re-export trong `__init__.py`, bí danh cấp module (`ConflictError = ConflictException`), `from x import *`. Không thấy module trong repo thì xếp vào `external`.
4. Builtin (`len`, `print`, ...) xếp vào `external`.
5. Suy kiểu nhẹ: `x = Foo()` hoặc `x = argparse.ArgumentParser()` (phép gán đơn giản gần nhất trong phạm vi bao ngoài, kể cả biến module của module khác) rồi `x.m()` resolve theo kiểu của `x` (`assigned`). Tương tự, `Foo().m()` và `select(...).where()` resolve theo kết quả lời gọi trước (`receiver`).
6. Cuối cùng là tra tên toàn repo (`name`): tên trơn chỉ khớp hàm/class cấp module; `obj.m()` khớp mọi method tên `m`. Có 1 ứng viên thì `resolved`, nhiều thì `ambiguous`. Không có ứng viên nhưng `m` là method của kiểu builtin (`append`, `join`, ...) thì `external` (`builtin_method`), còn lại là `unresolved_internal`.

### Giới hạn đã biết

- Không suy kiểu thật. Kiểu chỉ biết qua phép gán đơn giản `x = ...`. Không theo `self.x = Foo()`, giá trị trả về của hàm trong repo, annotation, tham số hay các nhánh `if`. Phép gán cuối cùng trong một phạm vi được dùng, bất kể thứ tự thực thi.
- `via=name` là đoán theo tên. Đây là nguồn sai chính: `obj.get()` sẽ khớp mọi method `get` trong repo, kể cả class giả trong test.
- `resolved` với `self.m()` có thể sai khi subclass override `m` (heuristic chọn định nghĩa gần nhất theo class tĩnh).
- Không hiểu decorator, metaclass, `getattr`, `__getattr__`, monkey patch, đăng ký động, attribute do framework sinh ra (`Model.objects`). Đối số của `functools.partial` và callback không được tính là cạnh.
- Thư mục trong repo trùng tên một package bên thứ ba (ví dụ thư mục `alembic/` chứa migration) làm import của package đó bị coi là nội bộ, nên lời gọi rơi vào `unresolved_internal`.
- Import bên trong hàm được coi như import cấp file. Import có điều kiện (`try/except ImportError`) lấy định nghĩa xuất hiện sau cùng.
- Định nghĩa lại cùng tên trong cùng phạm vi (ví dụ property getter/setter) được gộp làm một id.
- `external` chỉ có nghĩa là "không thuộc repo", không kiểm tra package đó có tồn tại hay không.

## Tiêu chí đạt (gợi ý, cần chỉnh)

Tiêu chí độ chính xác nằm trong [ACCURACY.md](ACCURACY.md).

| Tiêu chí | Ngưỡng gợi ý |
|---|---|
| Thời gian quét một repo cỡ Django (~2.900 file, ~530k dòng), lần chạy thứ hai, `--no-tracemalloc` | ≤ 60 s tổng; riêng parse ≤ 15 s |
| Tỷ lệ file có lỗi parse | ≤ 1% (file cố tình sai cú pháp trong test được chấp nhận) |
| Bộ nhớ đỉnh Python (tracemalloc) cho repo cỡ Django | ≤ 500 MB |
