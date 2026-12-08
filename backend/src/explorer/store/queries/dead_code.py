"""Ứng viên code chết: hàm và method không có lời gọi nào tới trong đồ thị.

Đây là **ứng viên để xem lại, không phải kết luận**. Đồ thị tĩnh thiếu nhiều cách một hàm
được dùng (xem DEAD_CODE_LIMITATIONS), nên luôn phải kiểm tra trước khi xóa.

Ý tưởng lấy từ mục "dead code candidates" của codebase-memory-mcp (hàm không có caller, trừ
điểm vào; xem docs/reference-codebase-memory-mcp.md). Các quy tắc loại trừ bên dưới là của
dự án này.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select

from ...analysis.graph import CALL_KINDS, INHERITS, OVERRIDES, REFERENCES
from ...analysis.kinds import FUNCTION, METHOD
from ...analysis.test_detection import is_test_file, is_ts_test_file
from ...tenancy import RepoScope
from ..models import Edge, Node, Ref
from .rows import NodeInfo

DEAD_CODE_LIMITATIONS = (
    ("Python và TypeScript/JavaScript: mọi lần nhắc tới hàm mà không gọi (đối số, `return`, "
     "giá trị trong dict hay object, list, phép gán, decorator) tìm được qua phạm vi, import "
     "hoặc `self`/`this` đều tính là dùng (cạnh REFERENCES), kể cả khi giá trị đó không bao "
     "giờ được gọi. Hàm chỉ được nhắc tới trong code chết khác vì vậy không bị liệt kê. Java "
     "chỉ nhận ra hàm dùng như giá trị qua tham chiếu method `Foo::bar`, `Foo::new`."),
    ("Hàm được công cụ gọi theo tên quy ước (ví dụ hook của plugin) bị liệt kê. Riêng "
     "`upgrade`/`downgrade` trong thư mục `migrations/versions` hoặc `alembic/versions` được "
     "coi là điểm vào Alembic nên đã được loại."),
    ("Method ghi đè method của lớp cha ngoài repo (hook của framework như `get`, `setUp`, "
     "`save`) bị liệt kê, vì đồ thị không lưu lớp cha ngoài repo."),
    ("Lời gọi động (`getattr`, tên dựng từ chuỗi), lời gọi từ template, cấu hình hay từ repo "
     "khác không có trong đồ thị."),
    ("Hàm công khai của một thư viện có thể chỉ được gọi từ bên ngoài repo."),
    ("Chỉ xét hàm và method. Class và biến không được kiểm tra."),
    ("Java: constructor không được kiểm tra (framework như Spring, JPA, Jackson tạo đối tượng "
     "bằng reflection). Method có @Override bị loại, kể cả khi lớp cha ngoài repo không bao "
     "giờ gọi nó. Lời gọi có receiver không biết kiểu (tham số lambda, generic T) không thành "
     "cạnh, nên method chỉ được gọi theo cách đó bị liệt kê."),
    ("TypeScript/JavaScript: hàm mà entry của package không `private` export ra được coi là "
     "điểm vào. Lời gọi qua receiver không biết kiểu (tham số callback, `const app = "
     "express(); app.use()`) và lời gọi mà receiver là kết quả của thư viện (ước lượng là "
     "external) không thành cạnh, nên hàm chỉ được gọi theo cách đó bị liệt kê."),
    ("Repo nhiều ngôn ngữ: lời gọi xuyên ngôn ngữ (Python gọi Java qua py4j, JNI, frontend gọi "
     "API của backend) không có trong đồ thị, nên hàm chỉ được gọi từ ngôn ngữ khác bị liệt "
     "kê."),
    ("Code hỗ trợ test không được xét: mọi hàm trong file test, trong thư mục `tests`/`test`/"
     "`__tests__`/`e2e`, và trong `conftest.py` (fake, helper, harness thường được dùng qua "
     "callback hoặc instance mà đồ thị không thấy). Helper test chết thật vì vậy không được "
     "báo."),
    ("TypeScript/JavaScript: method vòng đời của React class component (`render`, "
     "`componentDidMount`, `componentDidCatch`, `getDerivedStateFromError`...) được coi là "
     "điểm vào ở mọi class, kể cả class không kế thừa `React.Component`."),
    ("Go: hàm và method viết hoa của package thư viện (không phải `main`, không dưới "
     "`internal/`) có thể được gọi từ ngoài repo nên không được xét; method trùng tên method "
     "của interface thư viện chuẩn (`String`, `Error`, `ServeHTTP`...) và code sinh ra "
     "(`// Code generated ... DO NOT EDIT.`) cũng vậy. Method cài đặt interface trong repo "
     "được nhận ra bằng tên, số tham số và số kết quả; method chỉ thoả mãn interface của thư "
     "viện ngoài (ngoài danh sách thư viện chuẩn ở trên) vẫn có thể bị liệt kê."),
)

# Decorator biến method thành thuộc tính hoặc khai báo: được dùng mà không có lời gọi.
# `Override` (Java): method ghi đè được gọi qua lớp cha hoặc interface, có thể ngoài repo.
_ATTRIBUTE_DECORATORS = frozenset({
    "property", "cached_property", "setter", "getter", "deleter", "abstractmethod",
    "overload", "override", "Override"})
# Tên được Python, JVM, CLR hoặc công cụ gọi theo quy ước. `<init>`: constructor Java/C#;
# `<clinit>`: static constructor C# (runtime gọi, không có lời gọi trong code).
_CONVENTION_NAMES = frozenset({"main", "<init>", "<clinit>"})
# Method React gọi trên class component; lớp cha `React.Component` nằm ngoài repo nên không có
# cạnh OVERRIDES tới chúng.
_REACT_LIFECYCLE = frozenset({
    "render", "componentDidMount", "componentDidUpdate", "componentWillUnmount",
    "shouldComponentUpdate", "getSnapshotBeforeUpdate", "componentDidCatch",
    "getDerivedStateFromError", "getDerivedStateFromProps", "UNSAFE_componentWillMount",
    "UNSAFE_componentWillReceiveProps", "UNSAFE_componentWillUpdate"})
_TS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")


def _by_convention(info: NodeInfo) -> bool:
    """Hàm được runtime hay ngôn ngữ gọi mà không có lời gọi trong code: `main`, constructor
    Java/C#/TS/JS (`new Foo()` và DI như NestJS không thành cạnh tới `constructor`), finalizer
    C# (`~Foo`, do GC gọi) và toán tử/chuyển kiểu C# (`a + b`, `(decimal)x` không thành
    lời gọi)."""
    name = info.name
    if name in _CONVENTION_NAMES:
        return True
    if info.kind == METHOD and name == "constructor" and info.path.endswith(_TS_EXTENSIONS):
        return True
    return info.path.endswith(".cs") and (
        name.startswith(("~", "operator ")) or " operator " in name)


# Thư mục chứa code hỗ trợ test (fake, helper, harness e2e).
_TEST_DIRS = frozenset({"tests", "test", "__tests__", "e2e"})
# Project test C# theo quy ước đặt tên (`MyApp.Tests/`, `MyApp.UnitTests/`, `MyApp.Test/`).
_CS_TEST_PROJECTS = (".Tests", ".Test", "Tests")


def is_test_support(path: str) -> bool:
    """File test hoặc code hỗ trợ test: file test theo quy ước pytest/TS, `conftest.py`, hoặc
    file nằm dưới thư mục `tests`, `test`, `__tests__`, `e2e` (C#: project `*.Tests`), kể
    cả repo mẫu trong `tests/fixtures/` (không phải code sản phẩm)."""
    *dirs, name = path.split("/")
    return (name == "conftest.py" or any(d in _TEST_DIRS for d in dirs)
            or (name.endswith(".cs") and any(d.endswith(_CS_TEST_PROJECTS) for d in dirs))
            or name.endswith("_test.go")
            or is_test_file(path) or is_ts_test_file(path))


@dataclass(frozen=True, slots=True)
class DeadCode:
    candidates: list[NodeInfo]  # sắp theo file rồi dòng
    limitations: tuple[str, ...]

    @property
    def total(self) -> int:
        return len(self.candidates)


def _ancestors(cls: str, bases: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    todo = list(bases.get(cls, []))
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            todo.extend(bases.get(current, []))
    return seen


def dead_code(scope: RepoScope) -> DeadCode:
    """Loại khỏi danh sách: node có cạnh gọi hoặc cạnh REFERENCES tới (mọi mức tin cậy, kể
    cả low, để thận trọng);
    ứng viên của một lời gọi ambiguous; hàm có decorator điểm vào (`@router.get`,
    `@mcp.tool`, `@pytest.fixture`...); bài test và code hỗ trợ test (`is_test_support`);
    method `__dunder__`; property; method vòng đời React trong file TS/JS; và method ghi đè
    method của lớp cha trong repo (có thể được gọi qua lớp cha)."""
    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    called = set(s.scalars(select(Edge.target_id).where(
        Edge.tenant_id == t, Edge.repo_id == r, Edge.kind.in_((*CALL_KINDS, REFERENCES)),
        Edge.source_id != Edge.target_id).distinct()))
    called |= set(s.scalars(select(func.unnest(Ref.candidates)).where(
        Ref.tenant_id == t, Ref.repo_id == r).distinct()))

    # Method có cạnh OVERRIDES đi ra ghi đè hoặc cài đặt một method trong repo, nên có thể
    # được gọi qua kiểu cha. So tên (bên dưới) không thấy cài đặt interface tường minh của C#
    # (`void IFoo.Run()` có tên `IFoo.Run`), cạnh OVERRIDES thì có.
    overriding = set(s.scalars(select(Edge.source_id).where(
        Edge.tenant_id == t, Edge.repo_id == r, Edge.kind == OVERRIDES).distinct()))

    bases: dict[str, list[str]] = {}
    for source, target in s.execute(select(Edge.source_id, Edge.target_id).where(
            Edge.tenant_id == t, Edge.repo_id == r, Edge.kind == INHERITS)):
        bases.setdefault(source, []).append(target)

    rows = [NodeInfo.of(n) for n in s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, Node.kind.in_((FUNCTION, METHOD))))]
    methods: dict[str, set[str]] = {}
    for info in rows:
        if info.kind == METHOD and info.parent_id is not None:
            methods.setdefault(info.parent_id, set()).add(info.name)

    def overrides(info: NodeInfo) -> bool:
        if info.kind != METHOD or info.parent_id is None:
            return False
        if info.id in overriding:
            return True
        return any(info.name in methods.get(base, ())
                   for base in _ancestors(info.parent_id, bases))

    candidates = [
        info for info in rows
        if info.id not in called
        and info.entry_decorator is None
        and not info.is_test
        and not is_test_support(info.path)
        and not (info.name.startswith("__") and info.name.endswith("__"))
        and not _by_convention(info)
        and not (info.kind == METHOD and info.name in _REACT_LIFECYCLE
                 and info.path.endswith(_TS_EXTENSIONS))
        and not any(d.rsplit(".", 1)[-1] in _ATTRIBUTE_DECORATORS for d in info.decorators)
        and not overrides(info)
    ]
    candidates.sort(key=lambda info: (info.path, info.line or 0, info.id))
    return DeadCode(candidates, DEAD_CODE_LIMITATIONS)
