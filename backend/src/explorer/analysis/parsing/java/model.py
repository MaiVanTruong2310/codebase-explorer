"""Kết quả trích xuất một file Java: type, method, lời gọi, tham chiếu method, import.

Chỉ giữ tên, kiểu đã khai báo, số dòng và đường dẫn tương đối, không giữ nội dung code.

Tên trong file (qualname):
- type: theo owner, ví dụ `Order`, `Order.Builder` (type lồng không bị gộp khi trùng tên);
- method: `<type>.<tên>(<kiểu tham số rút gọn>)`, ví dụ `Order.find(Long)`, `Log.add(String...)`;
- constructor: `<type>.<init>(<kiểu tham số>)`.
Method luôn kèm chữ ký, nên thêm một overload không làm đổi ID của method cũ.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Loại biểu thức receiver (`Expr.kind`).
THIS = "this"
SUPER = "super"
NAME = "name"  # một tên: biến, field hoặc tên type
FIELD = "field"  # `<target>.<name>`
NEW = "new"  # `new T(...)`: name là kiểu
TYPED = "typed"  # biểu thức có kiểu viết sẵn: ép kiểu `(T) x`, chuỗi literal (String)
CALL = "call"  # `<target>.<name>(...)` hoặc `<name>(...)`
OTHER = "other"  # không suy được (toán tử, mảng, lambda...)

# Loại lời gọi (`JavaCall.kind`).
METHOD_CALL = "method"
CONSTRUCTOR_CALL = "new"
THIS_CONSTRUCTOR = "this()"
SUPER_CONSTRUCTOR = "super()"

CONSTRUCTOR_NAME = "<init>"


@dataclass(frozen=True, slots=True)
class Expr:
    kind: str
    name: str = ""
    target: Expr | None = None
    argc: int = 0
    args: tuple[Expr, ...] = ()  # chỉ với CALL: đối số, để chọn overload


@dataclass(frozen=True, slots=True)
class Local:
    """Biến cục bộ hoặc tham số. `type` None: không biết kiểu (lambda, `var` không rõ, generic
    `T`, hoặc khai báo hai lần với hai kiểu khác nhau). Vẫn phải ghi để che field cùng tên."""

    type: str | None
    via: str  # "annotation" (kiểu viết ra) hoặc "assigned" (`var x = new Foo()`)
    # Tham số generic cấp đầu đã bỏ generic lồng: `Map<String, List<Pet>>` -> ("String",
    # "List"). Chuỗi rỗng nếu là `?` không có cận trên.
    args: tuple[str, ...] = ()
    # Biểu thức gán cho biến khi kiểu không viết ra (`var x = repo.Find(1)` của C#): resolver
    # suy kiểu từ biểu thức này lúc cần. Java không dùng (chỉ suy `var x = new Foo()`).
    value: Expr | None = None


@dataclass(slots=True)
class JavaType:
    qualname: str
    name: str
    kind: str  # class | interface | enum | record | annotation
    line: int
    end_line: int
    outer: str | None  # qualname của type chứa nó
    annotations: list[str] = field(default_factory=list)
    superclass: str | None = None  # kiểu đã bỏ generic, ví dụ "BaseService"
    interfaces: list[str] = field(default_factory=list)
    fields: dict[str, str | None] = field(default_factory=dict)  # tên -> kiểu
    field_args: dict[str, tuple[str, ...]] = field(default_factory=dict)  # tham số generic
    # Tham số generic của lớp cha/interface, theo tên đã bỏ generic:
    # `implements JpaRepository<Owner, Integer>` -> {"JpaRepository": ("Owner", "Integer")}.
    super_args: dict[str, tuple[str, ...]] = field(default_factory=dict)
    type_params: frozenset[str] = frozenset()
    record_components: list[str] = field(default_factory=list)
    # Biến cục bộ của các khối `static {}` và `{}` (gộp chung; lời gọi trong đó có phạm vi là
    # type nên không phân biệt được từng khối).
    init_locals: dict[str, Local] = field(default_factory=dict)


@dataclass(slots=True)
class JavaMethod:
    qualname: str
    name: str  # CONSTRUCTOR_NAME với constructor
    owner: str  # qualname của type
    line: int
    end_line: int
    params: list[str] = field(default_factory=list)  # kiểu rút gọn, varargs có "..."
    varargs: bool = False
    # Số tham số tối thiểu khi có tham số mặc định (C# `int c = 1`); None: bằng số tham số
    # (Java không có tham số mặc định).
    min_params: int | None = None
    return_type: str | None = None
    return_args: tuple[str, ...] = ()  # tham số generic của kiểu trả về
    is_constructor: bool = False
    is_static: bool = False
    is_private: bool = False  # method private không ghi đè và không bị ghi đè
    annotations: list[str] = field(default_factory=list)
    locals: dict[str, Local] = field(default_factory=dict)
    type_params: frozenset[str] = frozenset()  # của method và các type bao ngoài


@dataclass(frozen=True, slots=True)
class JavaCall:
    scope: str  # qualname của method chứa lời gọi, hoặc của type (khởi tạo field, khối static)
    line: int
    kind: str  # METHOD_CALL | CONSTRUCTOR_CALL | THIS_CONSTRUCTOR | SUPER_CONSTRUCTOR
    name: str  # tên method, hoặc kiểu với CONSTRUCTOR_CALL
    receiver: Expr | None  # None: gọi không có receiver, `m()`
    argc: int
    # Đối số, dùng để chọn overload khi biết kiểu. Rỗng nếu không cần.
    args: tuple[Expr, ...] = ()
    # Lời gọi nằm trong class ẩn danh `new T() {...}`: kiểu T, để `m()` tìm method của T trước.
    anonymous_base: str | None = None
    # Lời gọi nằm trong khối khởi tạo `static {}` / `{}` (scope là type): chỉ lời gọi này mới
    # thấy biến cục bộ của khối (`JavaType.init_locals`).
    init_block: bool = False


@dataclass(frozen=True, slots=True)
class JavaRef:
    """Tham chiếu method `X::m` (truyền method như giá trị). `Foo::new` có `name` là
    CONSTRUCTOR_NAME và receiver là kiểu Foo."""

    scope: str
    line: int
    receiver: Expr
    name: str
    init_block: bool = False  # như `JavaCall.init_block`


@dataclass(slots=True)
class JavaFile:
    rel_path: str
    package: str  # "" nếu không khai báo package
    lines: int
    has_error: bool
    imports: dict[str, str] = field(default_factory=dict)  # tên ngắn -> tên đầy đủ
    star_imports: list[str] = field(default_factory=list)  # `import a.b.*` -> "a.b"
    static_imports: dict[str, str] = field(default_factory=dict)  # member -> class đầy đủ
    static_star_imports: list[str] = field(default_factory=list)  # class đầy đủ
    types: list[JavaType] = field(default_factory=list)
    methods: list[JavaMethod] = field(default_factory=list)
    calls: list[JavaCall] = field(default_factory=list)
    refs: list[JavaRef] = field(default_factory=list)
