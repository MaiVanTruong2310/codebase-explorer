"""Kết quả trích xuất một file TypeScript/JavaScript: định nghĩa, lời gọi, import, export.

Chỉ giữ tên, số dòng và đường dẫn tương đối, không giữ nội dung code. Xem
`docs/design/typescript-javascript-plan.md`.

Tên trong file (qualname):
- class, interface, enum, hàm cấp module: tên (`A`, `f`); hàm hoặc class không tên được
  `export default` có tên `default`;
- method, getter, setter, field là arrow function: `<class>.<tên>` (`A.m`, `A.constructor`);
- hàm có tên lồng trong hàm hoặc method: `<cha>.<tên>` (`f.inner`, `A.m.helper`);
- trong `namespace NS { }`: tiền tố `NS.`;
- bài test ảo: tiêu đề các `describe` và của `it/test` nối bằng ` > `; hook: `<describe> >
  beforeEach`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Loại lời gọi (`TsCall.kind`).
CALL = "call"  # `f()`, `a.b.c()`
NEW = "new"  # `new A()`
JSX = "jsx"  # `<Comp />`, `<Item.Row>`
SUPER_CALL = "super()"  # `super(...)` trong constructor
REF = "ref"  # tên hàm truyền như giá trị (TsFile.refs), không phải lời gọi

# Kiểu receiver biết được nhờ đâu (`TsCall.recv_via`, `TsDef.fields`).
VIA_ASSIGNED = "assigned"  # `x = new A()`, `new A().m()`
VIA_ANNOTATION = "annotation"  # `x: A`, tham số `p: A`, field `private repo: Repo`

# Tên cục bộ đầu tiên của đường dẫn lời gọi được khai báo ở đâu (`TsCall.binding`).
B_DEF = "def"  # hàm, class hoặc namespace khai báo trong file (`binding_qual` là qualname)
B_IMPORT = "import"  # binding import cấp module (không tính `import type`)
B_LOCAL = "local"  # biến, tham số: giá trị không biết là gì
B_FREE = "free"  # không khai báo ở đâu trong file: biến toàn cục (console, window...)
B_THIS = "this"
B_SUPER = "super"
B_NONE = "none"  # receiver không phải chuỗi tên (`f().g()`, `a[0].b()`)

# Loại import (`TsImport.kind`).
STATIC = "static"  # `import ... from`, `import x = require()`
REQUIRE = "require"  # `require("m")` của CommonJS
DYNAMIC = "dynamic"  # `import("m")` với chuỗi cố định
SIDE_EFFECT = "side_effect"  # `import "m"`

NAMESPACE = "*"  # `imported` của `import * as ns`, `require()` gán cho một tên, `export *`
DEFAULT = "default"

# Loại định nghĩa trong `TsDef.form`.
F_CLASS = "class"
F_INTERFACE = "interface"
F_ENUM = "enum"
F_FUNCTION = "function"
F_METHOD = "method"
F_NAMESPACE = "namespace"  # không thành node, chỉ để resolve `NS.f()`
# Object literal hoặc object cấp module có thuộc tính là hàm (giai đoạn 3, T11): không thành
# node, chỉ để resolve `obj.f()`. Thuộc tính là hàm thành FUNCTION `obj.f`.
F_OBJECT = "object"
F_TEST = "test"  # bài test ảo
F_HOOK = "hook"  # beforeEach/afterAll... của một describe

# Tên export đặc biệt cho giá trị của cả module CommonJS: `module.exports = X`, `exports = X`
# và `export = X` của TS (T11). `require("m")` trả về đúng giá trị này.
MODULE_EXPORTS = "module.exports"


@dataclass(slots=True)
class TsDef:
    qualname: str
    name: str
    form: str  # F_*
    line: int
    end_line: int
    parent: str | None  # qualname của định nghĩa chứa nó; None là file
    decorators: list[str] = field(default_factory=list)
    # Tên lớp cha (class) hoặc interface cha (interface) như viết trong mã: `B`, `ns.B`.
    extends: list[str] = field(default_factory=list)
    implements: list[str] = field(default_factory=list)
    is_static: bool = False
    # Chỉ với class: field có kiểu biết được -> (tên kiểu như viết trong mã, VIA_*). Gồm tham
    # số constructor có `private`/`public`/`readonly` (NestJS DI).
    fields: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Giai đoạn 3 (T11): định nghĩa là thuộc tính của cha (thuộc tính hàm của object literal,
    # `X.f = function`, `X.prototype.m = function`), khác hàm lồng khai báo trong thân cha.
    # Chỉ thuộc tính mới được tìm qua `X.f()` khi X là hàm.
    prop: bool = False
    # Chỉ với F_OBJECT: thuộc tính trỏ tới một tên cấp module (`{ f }`, `{ get: getUser }`).
    aliases: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TsCall:
    scope: str  # qualname của định nghĩa có tên gần nhất chứa lời gọi; "" là cấp file
    line: int
    kind: str  # CALL | NEW | JSX | SUPER_CALL
    # Chuỗi tên của biểu thức được gọi: `f()` -> ("f",), `ns.a.f()` -> ("ns", "a", "f"),
    # `this.m()` -> ("this", "m"). Rỗng khi binding là B_NONE.
    path: tuple[str, ...]
    name: str  # tên cuối cùng được gọi (`f`, `m`); "" nếu không biết
    binding: str  # B_*
    binding_qual: str = ""  # với B_DEF: qualname của định nghĩa mà tên đầu trỏ tới
    cls: str | None = None  # class bao quanh (cho `this`/`super`), None ngoài class
    # Kiểu của receiver khi biết (giai đoạn 2): `x.m()` với `x: A` hoặc `x = new A()`, và
    # `new A().m()`. Tên kiểu như viết trong mã (`A`, `ns.A`); "" nếu không biết.
    recv_type: str = ""
    recv_via: str = ""  # VIA_ASSIGNED | VIA_ANNOTATION
    # Giai đoạn 3 (T9): receiver là kết quả của một lời gọi khác, hoặc biến gán từ kết quả
    # đó. Đây là lời gọi gốc của chuỗi: `expect(x).toBe()` -> `expect(x)`; `const r =
    # await fetch(u); r.json()` -> `fetch(u)`. Resolver resolve lời gọi gốc: nếu nó ra ngoài
    # repo thì lời gọi này cũng được tính là ra ngoài (ước lượng).
    recv_root: TsCall | None = None


@dataclass(frozen=True, slots=True)
class TsImport:
    specifier: str
    kind: str  # STATIC | REQUIRE | DYNAMIC | SIDE_EFFECT
    line: int
    local: str = ""  # tên cục bộ; "" nếu không gán cho tên nào
    imported: str = ""  # tên được export: DEFAULT, NAMESPACE hoặc tên; "" nếu không gán
    type_only: bool = False


@dataclass(frozen=True, slots=True)
class TsExport:
    """Một tên được export. Re-export có `specifier`; export cục bộ có `local`.

    - `export function f` -> ("f", local="f"); `export default Foo` -> ("default", "Foo");
    - `export { a as b }` -> ("b", local="a");
    - `export { x as y } from "m"` -> ("y", specifier="m", imported="x");
    - `export * from "m"` -> ("*", specifier="m", imported="*");
    - `export * as ns from "m"` -> ("ns", specifier="m", imported="*");
    - CommonJS (giai đoạn 3): `module.exports = f` -> (MODULE_EXPORTS, local="f");
      `exports.g = g` -> ("g", local="g"); `exports.h = function` -> ("h", local="exports.h");
      `module.exports = require("./x")` -> (MODULE_EXPORTS, specifier="./x", imported="*").
    """

    exported: str
    local: str | None = None
    specifier: str | None = None
    imported: str | None = None
    # Chỉ là kiểu: `export type { Foo }`, `export { type Foo }`, `export interface Foo`,
    # `export type Foo = ...`. Value cùng tên (`export { Foo } from "./impl"`) được ưu tiên.
    type_only: bool = False


@dataclass(slots=True)
class TsFile:
    rel_path: str
    language: str  # "typescript" | "javascript"
    lines: int
    has_error: bool
    defs: list[TsDef] = field(default_factory=list)
    calls: list[TsCall] = field(default_factory=list)
    imports: list[TsImport] = field(default_factory=list)
    exports: list[TsExport] = field(default_factory=list)
    # Tên cấp module là binding import (không tính `import type`): tên cục bộ -> import.
    import_bindings: dict[str, TsImport] = field(default_factory=dict)
    # Tên cấp module khai báo là định nghĩa: tên -> qualname (gồm namespace).
    module_defs: dict[str, str] = field(default_factory=dict)
    # Cạnh USES_FIXTURE: (qualname bài test, qualname hook).
    fixture_uses: list[tuple[str, str]] = field(default_factory=list)
    is_test_file: bool = False
    # Tên hàm truyền như giá trị: đối số `arr.map(fmt)`, thuộc tính JSX `onClick={handle}`.
    # Cùng kiểu với lời gọi (kind REF), resolve như lời gọi nhưng thành cạnh REFERENCES.
    refs: list[TsCall] = field(default_factory=list)
    # Mọi binding import cấp module, kể cả `import type`: dùng để tìm tên kiểu.
    type_bindings: dict[str, TsImport] = field(default_factory=dict)
    # Tên khai báo bằng `type X = ...` ở mọi cấp: tên này không phải kiểu dựng sẵn (T10).
    type_aliases: set[str] = field(default_factory=set)
