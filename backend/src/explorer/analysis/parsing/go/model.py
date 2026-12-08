"""Mô hình dữ liệu của một file Go sau khi trích xuất, độc lập với tree-sitter.

Kiểu (`TypeExpr`) và biểu thức (`Expr`) chỉ giữ phần resolver cần để suy kiểu receiver: tên
kiểu, phần tử của slice/map/chan, kết quả của kiểu hàm. Con trỏ được bỏ (`*T` như `T`) vì
method set của `T` và `*T` dùng chung khi gọi qua biến. Tham số kiểu của generic bị bỏ ở
giai đoạn 1 (`List[int]` như `List`).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class TName:
    """Kiểu có tên: `T` (pkg None) hoặc `pkg.T` (pkg là tên import trong file)."""

    pkg: str | None
    name: str


@dataclass(frozen=True, slots=True)
class TSlice:
    """Slice hoặc mảng."""

    elem: TypeExpr | None


@dataclass(frozen=True, slots=True)
class TMap:
    key: TypeExpr | None
    value: TypeExpr | None


@dataclass(frozen=True, slots=True)
class TChan:
    elem: TypeExpr | None


@dataclass(frozen=True, slots=True)
class TFunc:
    """Kiểu hàm; chỉ giữ kết quả, đủ để suy kiểu của `f()` khi `f` là biến kiểu hàm."""

    results: tuple[TypeExpr | None, ...]


@dataclass(frozen=True, slots=True)
class TStruct:
    """Struct không tên (`[]struct{ name string; fn func() }` của test dạng bảng). Field nhúng
    mang tên kiểu."""

    fields: tuple[tuple[str, TypeExpr | None], ...]


TypeExpr = TName | TSlice | TMap | TChan | TFunc | TStruct

# Loại biểu thức (`Expr.kind`).
E_NAME = "name"  # x
E_SELECT = "select"  # base.name
E_CALL = "call"  # base(args); `type` có giá trị với new(T), make(T, ...)
E_CONVERT = "convert"  # T(x) mà cú pháp biết chắc là kiểu ([]byte(s), List[int](x))
E_COMPOSITE = "composite"  # T{...}
E_ADDR = "addr"  # &x, *x, (x), x[a:b]: cùng kiểu với base (bỏ con trỏ)
E_RECV = "recv"  # <-ch
E_INDEX = "index"  # base[i]
E_ASSERT = "assert"  # base.(T)
E_FUNC = "func"  # func literal; `type` là TFunc
E_OTHER = "other"


@dataclass(frozen=True, slots=True)
class Expr:
    kind: str
    name: str = ""
    base: Expr | None = None
    type: TypeExpr | None = None
    args: tuple[Expr, ...] = ()


@dataclass(frozen=True, slots=True)
class Binding:
    """Một tên cục bộ có hiệu lực từ vị trí (`line`, `col`) tới hết dòng `end` (tham số,
    receiver, `:=`, `var`, biến của `range`, alias của type switch trong từng `case`). Với
    `:=` và `var`, vị trí bắt đầu là cuối câu khai báo: vế phải của `user, err :=
    user.Current()` vẫn thấy tên `user` bên ngoài. Giá trị được suy kiểu tại (`vline`,
    `vcol`), đầu câu khai báo.

    Kiểu lấy từ `type` nếu khai báo rõ, nếu không thì suy từ `value`. `index >= 0`: lấy giá
    trị thứ `index` của `value` (`a, err := f()`); với `range` là vị trí khoá/giá trị.
    """

    name: str
    line: int
    end: int
    type: TypeExpr | None = None
    value: Expr | None = None
    index: int = -1
    range: bool = False
    col: int = 0
    vline: int = 0
    vcol: int = 0


@dataclass(slots=True)
class GoImport:
    path: str
    alias: str | None  # None: tên mặc định; "." và "_" như trong mã
    line: int


@dataclass(slots=True)
class GoFunc:
    """Hàm, method (có `receiver`), hàm literal gán cho biến cấp package, hoặc method khai báo
    trong interface (`abstract`, không thân)."""

    name: str
    qualname: str  # `F`, `T.M`, `init#2`
    line: int
    end_line: int
    receiver: str | None = None  # tên type của receiver, đã bỏ `*` và tham số kiểu
    receiver_name: str | None = None
    params: list[tuple[str, TypeExpr | None]] = field(default_factory=list)
    results: tuple[TypeExpr | None, ...] = ()
    type_params: frozenset[str] = frozenset()
    bindings: list[Binding] = field(default_factory=list)
    abstract: bool = False


@dataclass(slots=True)
class GoTypeDecl:
    name: str
    line: int
    end_line: int
    kind: str  # "struct" | "interface" | "alias" | "other"
    fields: list[tuple[str, TypeExpr | None]] = field(default_factory=list)
    embeds: list[TName] = field(default_factory=list)
    methods: list[GoFunc] = field(default_factory=list)  # method của interface
    underlying: TypeExpr | None = None  # alias và `type X []T`


@dataclass(slots=True)
class GoVar:
    """Biến hoặc hằng cấp package."""

    name: str
    type: TypeExpr | None
    value: Expr | None
    index: int = -1


@dataclass(slots=True)
class GoCall:
    scope: str | None  # qualname của hàm chứa lời gọi; None nếu ở cấp package
    line: int
    callee: Expr
    col: int = 0


@dataclass(slots=True)
class GoRef:
    """Tên hàm hoặc method được dùng như giá trị (đối số, vế phải phép gán, `return`, phần tử
    của composite literal, giá trị gửi vào channel): `http.HandleFunc("/", h.serve)`."""

    scope: str | None
    line: int
    col: int
    expr: Expr


@dataclass(slots=True)
class GoFile:
    rel_path: str
    package: str
    lines: int
    has_error: bool
    is_test_file: bool
    imports: list[GoImport] = field(default_factory=list)
    types: list[GoTypeDecl] = field(default_factory=list)
    funcs: list[GoFunc] = field(default_factory=list)
    vars: list[GoVar] = field(default_factory=list)
    calls: list[GoCall] = field(default_factory=list)
    type_refs: list[TName] = field(default_factory=list)  # `pkg.T` được nhắc trong file
    refs: list[GoRef] = field(default_factory=list)
    generated: bool = False  # có dòng `// Code generated ... DO NOT EDIT.` trước `package`
    build: str = ""  # biểu thức của dòng `//go:build` trước `package`, rỗng nếu không có
