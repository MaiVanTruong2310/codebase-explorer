"""Kết quả trích xuất một file C#.

C# dùng lại model của Java (`parsing/java/model.py`: `JavaType`, `JavaMethod`, `JavaCall`,
`Expr`, `Local`) vì resolver cũng dùng chung (`resolve/java_resolver.py` tham số hoá bằng
`Platform`). Khác Java, một file C# có thể có nhiều namespace (namespace khối lồng nhau, hoặc
nhiều khối liền nhau), nên mỗi namespace là một **unit**: một `JavaFile` cùng `rel_path`, với
`package` là namespace và `using` của riêng phạm vi đó. Node vẫn theo file: `<file>::<qualname>`,
qualname không chứa namespace.

Tên trong file (qualname):
- type: `Order`, lồng: `Order.Line`;
- method: `Order.Find(int)` (kiểu tham số như viết, đã bỏ generic và namespace);
- constructor: `Order.<init>(int)`, static constructor: `Order.<clinit>()`;
- property, event có thân: `Order.Total`; indexer: `Order.this[int]`;
- operator: `Order.operator +(Order,Order)`; finalizer: `Order.~Order()`;
- local function: `<method>.<tên>(<tham số>)`, cha là method chứa nó;
- top-level statements: type `Program` và method `Program.<Main>$()`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..java.model import JavaCall, JavaFile

# Loại node của một method (mặc định METHOD).
FUNCTION_NODE = "function"  # local function

MAIN_NAME = "<Main>$"  # tên compiler đặt cho method chứa top-level statements
PROGRAM = "Program"
STATIC_CONSTRUCTOR_NAME = "<clinit>"


@dataclass(slots=True)
class CsFile:
    rel_path: str
    lines: int
    has_error: bool
    units: list[JavaFile] = field(default_factory=list)
    # `global using` trong file: có hiệu lực cho cả project.
    global_usings: list[str] = field(default_factory=list)
    global_static_usings: list[str] = field(default_factory=list)
    global_aliases: dict[str, str] = field(default_factory=dict)
    # qualname method -> qualname node cha, khi cha không phải type sở hữu (local function).
    parents: dict[str, str] = field(default_factory=dict)
    function_nodes: set[str] = field(default_factory=set)  # qualname là local function
    overrides: set[str] = field(default_factory=set)  # method có từ khoá `override`
    hides: set[str] = field(default_factory=set)  # method có từ khoá `new` (ẩn method cha)
    # Type khai báo `partial` (qualname); `Program` sinh từ top-level statements cũng là partial.
    partials: set[str] = field(default_factory=set)
    # Cài đặt interface tường minh (`R IFoo.M()`): qualname -> interface. Không gọi được qua
    # kiểu của class, chỉ qua interface; OVERRIDES chỉ nối tới method của interface đó.
    explicit: dict[str, str] = field(default_factory=dict)
    # Extension method (tham số đầu có `this`): qualname -> kiểu của tham số `this`.
    extensions: dict[str, str] = field(default_factory=dict)
    # Property, indexer, event có thân (qualname node METHOD), để nhận ra truy cập property.
    properties: set[str] = field(default_factory=set)
    # Truy cập thành viên `x.Name` không phải lời gọi: (chỉ số unit, lời gọi argc 0). Thành cạnh
    # CALLS chỉ khi resolve ra một property có thân (quyết định C3).
    accesses: list[tuple[int, JavaCall]] = field(default_factory=list)
    # Đã phải parse lại sau khi bỏ nhánh `#elif`/`#else` (file có `#if` làm lỗi cú pháp).
    preprocessed: bool = False
