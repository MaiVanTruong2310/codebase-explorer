"""Resolve lời gọi Java tới type và method trong repo.

Thứ tự (plan đa ngôn ngữ, mục 3.3): `this`/`super` -> cùng class và cây kế thừa -> kiểu tĩnh
của biến cục bộ, tham số, field -> import đơn và `import static` -> cùng package -> `import
pkg.*` -> `java.lang` -> không biết.

Khác resolver Python:
- **Không đoán theo tên** khi không biết kiểu của receiver: lời gọi thành `unresolved_internal`
  với `reason="unknown_receiver"`, không thành cạnh. Ưu tiên ít cạnh sai hơn đủ cạnh.
- Chọn overload theo **số đối số** (có tính varargs). Còn nhiều hơn một thì ambiguous.
- Giữ tham số generic của kiểu khai báo. Kiểu trả về của một số method thư viện hay gặp
  (`List<Pet>.get` -> `Pet`, `Optional`, `Map`, `Stream`, Spring Data, Mockito `verify`) lấy
  từ `java_library.py`, để lời gọi tiếp theo nối được vào repo.
- Lời gọi trên kết quả của lời gọi ra ngoài repo mà không biết kiểu trả về
  (`list.stream().map(...).count()`) là external với `via="external_chain"`: ước lượng, vì kết
  quả có thể là kiểu trong repo.

`via` dùng chung danh sách với Python (`confidence.py`): `self`, `super`, `import`, `scope`
(cùng package hoặc type lồng), `star_import`, `annotation` (kiểu khai báo của biến, field,
tham số, kiểu trả về, ép kiểu), `assigned` (`var x = new Foo()`, `new Foo().m()`), `builtin`
(`java.lang`), `inherited_external` (method của lớp cha ngoài repo).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field

from ..parsing.java.model import (
    CALL,
    CONSTRUCTOR_CALL,
    FIELD,
    NAME,
    NEW,
    SUPER,
    SUPER_CONSTRUCTOR,
    THIS,
    THIS_CONSTRUCTOR,
    TYPED,
    Expr,
    JavaCall,
    JavaFile,
    JavaMethod,
    JavaType,
    Local,
)
from .call_resolver import AMBIGUOUS, EXTERNAL, RESOLVED, UNRESOLVED, Resolution
from .java_library import (
    RETURNS,
    RETURNS_FIRST_ARG,
    SPRING_DATA_REPOSITORIES,
    SPRING_DATA_RETURNS,
    Spec,
)

# Type của java.lang dùng không cần import (danh sách thường gặp, không đầy đủ).
JAVA_LANG = frozenset({
    "Object", "String", "StringBuilder", "StringBuffer", "CharSequence", "Math", "StrictMath",
    "System", "Runtime", "Thread", "ThreadLocal", "Runnable", "Iterable", "Comparable",
    "AutoCloseable", "Cloneable", "Class", "ClassLoader", "Enum", "Record", "Void", "Number",
    "Boolean", "Byte", "Character", "Short", "Integer", "Long", "Float", "Double",
    "Throwable", "Exception", "Error", "RuntimeException", "IllegalArgumentException",
    "IllegalStateException", "NullPointerException", "UnsupportedOperationException",
    "IndexOutOfBoundsException", "ArrayIndexOutOfBoundsException", "ClassCastException",
    "ArithmeticException", "NumberFormatException", "InterruptedException",
    "CloneNotSupportedException", "ReflectiveOperationException", "ClassNotFoundException",
    "SecurityException", "StackOverflowError", "OutOfMemoryError", "AssertionError",
    "Override", "Deprecated", "SuppressWarnings", "FunctionalInterface", "SafeVarargs",
    "Process", "ProcessBuilder", "StackTraceElement",
})
PRIMITIVES = frozenset({"int", "long", "short", "byte", "char", "boolean", "float", "double",
                        "void"})
# Method của java.lang.Object: mọi type đều có.
OBJECT_METHODS = frozenset({"toString", "equals", "hashCode", "getClass", "notify",
                            "notifyAll", "wait", "clone", "finalize"})
# Method sinh tự động cho enum.
ENUM_METHODS = frozenset({"values", "valueOf", "ordinal", "name", "compareTo",
                          "getDeclaringClass", "describeConstable"})
# Annotation của Lombok sinh method không có trong mã nguồn.
LOMBOK_ANNOTATIONS = frozenset({"Data", "Getter", "Setter", "Value", "Builder", "SuperBuilder",
                                "With", "Wither", "ToString", "EqualsAndHashCode",
                                "Accessors", "Delegate"})
_LOMBOK_PREFIXES = ("get", "set", "is", "with", "builder", "toBuilder", "build", "can", "has")

@dataclass(frozen=True, slots=True)
class Platform:
    """Phần phụ thuộc nền tảng của resolver họ "Java-like" (Java, C#): kiểu dùng không cần
    import, method mọi object đều có, bảng kiểu trả về của thư viện chuẩn... Resolver dùng
    chung cho các ngôn ngữ có kiểu tĩnh, class và overload; ngôn ngữ nào khác ở đâu thì khai báo
    ở đây thay vì rẽ nhánh trong resolver."""

    implicit_types: frozenset[str]  # tên kiểu dùng không cần import (`java.lang`)
    implicit_prefix: str  # namespace của các kiểu đó
    primitives: frozenset[str]
    # Đoạn đầu viết thường của tên có chấm là tên package (quy ước Java).
    lowercase_packages: bool
    object_fqn: str
    object_methods: frozenset[str]
    enum_fqn: str
    enum_methods: frozenset[str]
    record_fqn: str | None  # lớp cha ngầm của record; None nếu không có
    returns: Mapping[tuple[str, str], Spec]
    returns_first_arg: frozenset[tuple[str, str]]
    spring_data: bool
    lombok: bool
    # C#: namespace lồng nhìn thấy namespace con theo tên tương đối (`Sub.Service` trong
    # namespace `MyApp`), và tên có chấm bắt đầu bằng một namespace gốc (`System`, `Microsoft`,
    # hoặc gốc namespace của repo) là tên đầy đủ, không ghép với `using`.
    nested_namespaces: bool = False
    namespace_roots: frozenset[str] = frozenset()


# Lý do không resolve được (`Resolution.reason`).
UNKNOWN_RECEIVER = "unknown_receiver"  # không biết kiểu của receiver
UNKNOWN_METHOD = "unknown_method"  # type trong repo nhưng không có method tên này
UNKNOWN_NAME = "unknown_name"  # `m()` không tìm thấy trong class, lớp cha hay static import
UNKNOWN_TYPE = "unknown_type"  # `new T()` với T không tìm thấy
GENERATED_MEMBER = "generated_member"  # method do compiler hoặc Lombok sinh (record, enum)


@dataclass(frozen=True, slots=True)
class TypeRef:
    """Kiểu đã resolve: trong repo (`fqn` có trong index) hoặc ngoài repo."""

    fqn: str
    in_repo: bool
    via: str
    # Tham số generic đã resolve (None nếu không biết), ví dụ List<Pet> -> (TypeRef(Pet),).
    args: tuple[TypeRef | None, ...] = ()

    def with_via(self, via: str) -> TypeRef:
        return TypeRef(self.fqn, self.in_repo, via, self.args)


# Lời gọi trên kết quả của một lời gọi ra ngoài repo mà không biết kiểu trả về (không có trong
# `java_library`): tính là external nhưng không chắc, vì kết quả có thể là kiểu trong repo.
EXTERNAL_CHAIN = "external_chain"


@dataclass(slots=True)
class TypeInfo:
    fqn: str
    file: JavaFile
    type: JavaType
    node_id: str
    methods: dict[str, list[MethodInfo]] = field(default_factory=dict)  # tên -> overload


@dataclass(slots=True)
class MethodInfo:
    method: JavaMethod
    owner: TypeInfo
    node_id: str


JAVA_PLATFORM = Platform(
    implicit_types=JAVA_LANG, implicit_prefix="java.lang", primitives=PRIMITIVES,
    lowercase_packages=True, object_fqn="java.lang.Object", object_methods=OBJECT_METHODS,
    enum_fqn="java.lang.Enum", enum_methods=ENUM_METHODS, record_fqn="java.lang.Record",
    returns=RETURNS, returns_first_arg=frozenset(RETURNS_FIRST_ARG), spring_data=True,
    lombok=True)


def type_fqn(file: JavaFile, qualname: str) -> str:
    return f"{file.package}.{qualname}" if file.package else qualname


def method_node_id(file: JavaFile, method: JavaMethod) -> str:
    return f"{file.rel_path}::{method.qualname}"


def type_node_id(file: JavaFile, jt: JavaType) -> str:
    return f"{file.rel_path}::{jt.qualname}"


_NO_LOCALS: dict[str, Local] = {}


def signature(params: list[str]) -> tuple[str, ...]:
    """Chữ ký để so ghi đè: `String...` và `String[]` là cùng kiểu tham số."""
    return tuple(p[:-3] + "[]" if p.endswith("...") else p for p in params)


def _arity_ok(m: JavaMethod, argc: int) -> bool:
    n = len(m.params)
    low = m.min_params if m.min_params is not None else n
    if m.varargs:
        return argc >= min(low, n - 1)
    return low <= argc <= n


_BOXED = {"int": "Integer", "long": "Long", "short": "Short", "byte": "Byte", "char": "Character",
          "boolean": "Boolean", "float": "Float", "double": "Double"}
_UNBOXED = {v: k for k, v in _BOXED.items()}
# Kiểu số chỉ có ở C#.
_CS_NUMBERS = frozenset({"decimal", "uint", "ulong", "ushort", "sbyte", "nint", "nuint"})
# Nới kiểu nguyên thủy hợp lệ (JLS 5.1.2), cộng chuyển đổi số ngầm của C# (kiểu chỉ có ở C#
# không xuất hiện trong mã Java, nên không đổi kết quả Java).
_WIDENING = {
    "byte": {"short", "int", "long", "float", "double", "ushort", "uint", "ulong", "decimal"},
    "sbyte": {"short", "int", "long", "float", "double", "decimal"},
    "short": {"int", "long", "float", "double", "decimal"},
    "ushort": {"int", "uint", "long", "ulong", "float", "double", "decimal"},
    "char": {"int", "long", "float", "double", "ushort", "uint", "ulong", "decimal"},
    "int": {"long", "float", "double", "decimal"},
    "uint": {"long", "ulong", "float", "double", "decimal"},
    "long": {"float", "double", "decimal"},
    "ulong": {"float", "double", "decimal"},
    "float": {"double"},
}
# Kiểu final của JDK (không có lớp con) và các kiểu cha của từng kiểu: `String` không truyền
# được cho `Number`, `Integer` không truyền được cho `CharSequence`.
_COMMON_SUPERS = frozenset({"Object", "Serializable", "Comparable", "Constable"})
# C#: interface mà kiểu số, string, bool, char của BCL cài; có hậu tố số tham số generic như
# extractor C# đặt tên (``IEquatable`1``).
_CS_VALUE_SUPERS = frozenset({"IComparable", "IConvertible", "IFormattable", "ValueType",
                              "IComparable`1", "IEquatable`1", "ISpanFormattable"})
_NUMBER_SUPERS = _COMMON_SUPERS | {"Number", "ConstantDesc"} | _CS_VALUE_SUPERS
_FINAL_SUPERS: dict[str, frozenset[str]] = {
    "String": _COMMON_SUPERS | {"CharSequence", "ConstantDesc", "IComparable", "IConvertible",
                                "ICloneable", "IEnumerable", "IComparable`1", "IEquatable`1",
                                "IEnumerable`1"},
    "Class": frozenset({"Object", "Serializable", "Type", "GenericDeclaration",
                        "AnnotatedElement", "Constable"}),
    "Boolean": _COMMON_SUPERS | _CS_VALUE_SUPERS,
    "Character": _COMMON_SUPERS | _CS_VALUE_SUPERS,
    **{b: _NUMBER_SUPERS for b in ("Byte", "Short", "Integer", "Long", "Float", "Double")},
    # Kiểu số chỉ có ở C# (không có bản đóng hộp kiểu Java).
    **{b: _NUMBER_SUPERS for b in _CS_NUMBERS},
}
_FINAL = frozenset({"String", "Class", *_BOXED, *_BOXED.values(), *_CS_NUMBERS})


@dataclass(frozen=True, slots=True)
class ArgType:
    """Kiểu đã biết của một đối số: tên ngắn và (nếu là type trong repo) TypeInfo."""

    simple: str
    info: TypeInfo | None = None
    has_external_ancestor: bool = True


def _array_to_varargs(param: str, arg: str) -> bool:
    """Truyền mảng cho tham số varargs cùng kiểu phần tử: `String[]` vào `String...`."""
    return param.endswith("...") and arg == param[:-3] + "[]"


def _exact(param: str, arg: ArgType | None, type_params: frozenset[str],
           ancestors: set[str]) -> bool:
    """Đối số chắc chắn truyền được cho tham số (không chỉ "có thể"): cùng tên kiểu, đóng/mở
    hộp hoặc nới kiểu nguyên thủy, hoặc tham số là tổ tiên trong repo của kiểu đối số."""
    if arg is None:
        return False
    p = param.removesuffix("...")
    a = arg.simple
    if _array_to_varargs(param, a):
        return True
    if a == p or p in type_params or p == "Object":
        return True
    if a in _FINAL:
        if _BOXED.get(a) == p or _UNBOXED.get(a) == p or p in _WIDENING.get(a, ()):
            return True
        return p in _FINAL_SUPERS.get(_BOXED.get(a, a), frozenset())
    return arg.info is not None and p in ancestors


def _compatible(param: str, arg: ArgType | None, type_params: frozenset[str],
                ancestors: set[str]) -> bool:
    """Đối số có thể truyền cho tham số không. Chỉ trả False khi chắc chắn không khớp; kiểu
    không biết thì coi là khớp."""
    if arg is None:
        return True
    if _array_to_varargs(param, arg.simple):
        return True
    p = param.removesuffix("...")
    if p in type_params or p == "Object":
        return True
    a = arg.simple
    if a == "null":
        return p not in _BOXED
    if a == p:
        return True
    if a in _FINAL:
        if _BOXED.get(a) == p or _UNBOXED.get(a) == p or p in _WIDENING.get(a, ()):
            return True
        unboxed = _UNBOXED.get(a)
        if unboxed is not None and p in _WIDENING.get(unboxed, ()):
            return True
        return p in _FINAL_SUPERS.get(_BOXED.get(a, a), frozenset())
    if arg.info is not None:
        if p in ancestors:
            return True
        # Class trong repo không bao giờ là kiểu nguyên thủy, kiểu đóng hộp, String hay Class.
        return arg.has_external_ancestor and p not in _FINAL and p not in _BOXED
    # Kiểu ngoài repo không final: không thể là String, kiểu nguyên thủy hay kiểu đóng hộp.
    return p not in _FINAL and p not in _BOXED


def _shared_dirs(a: str, b: str) -> int:
    """Số thư mục đầu chung của hai đường dẫn tương đối."""
    n = 0
    for x, y in zip(a.split("/")[:-1], b.split("/")[:-1], strict=False):
        if x != y:
            break
        n += 1
    return n


class _TypeTable(Mapping[str, TypeInfo]):
    """Bảng FQN -> TypeInfo giữ mọi type trùng FQN (ví dụ hai module Maven cùng có
    `com.x.App`). Tra theo FQN trả về bản gần file đang xét nhất (`near`, nhiều thư mục đầu
    chung nhất), hoà thì lấy bản gặp trước, giống cách mỗi module tự biên dịch."""

    def __init__(self) -> None:
        self._all: dict[str, list[TypeInfo]] = {}
        self.near: str | None = None

    def add(self, info: TypeInfo) -> None:
        self._all.setdefault(info.fqn, []).append(info)

    def __getitem__(self, fqn: str) -> TypeInfo:
        found = self._all[fqn]
        if len(found) == 1 or self.near is None:
            return found[0]
        near = self.near
        return max(found, key=lambda t: _shared_dirs(t.file.rel_path, near))

    def __iter__(self) -> Iterator[str]:
        return iter(self._all)

    def __len__(self) -> int:
        return len(self._all)

    def everything(self) -> Iterator[TypeInfo]:
        """Mọi type, kể cả các bản trùng FQN."""
        for infos in self._all.values():
            yield from infos


class JavaIndex:
    """Index toàn repo theo tên đầy đủ (FQN) và theo package. Type trùng FQN vẫn được index
    đủ (scope, method, kế thừa); tra theo FQN thì ưu tiên bản gần file đang resolve
    (`_TypeTable`)."""

    def __init__(self, files: list[JavaFile], platform: Platform = JAVA_PLATFORM) -> None:
        self.platform = platform
        self.types = _TypeTable()
        self._roots: frozenset[str] = frozenset()  # gốc namespace của repo, đặt sau vòng lặp
        self.packages: set[str] = set()
        # Khoá theo node_id, không theo FQN, vì FQN có thể trùng.
        self._supertypes: dict[str, tuple[list[TypeInfo], list[TypeRef]]] = {}
        self._methods: dict[tuple[str, str], list[MethodInfo]] = {}
        self.scopes: dict[tuple[str, str], tuple[TypeInfo, JavaMethod | None]] = {}
        for jf in files:
            self.packages.add(jf.package)
            by_qualname: dict[str, TypeInfo] = {}
            for jt in jf.types:
                if jt.qualname in by_qualname:
                    continue
                info = TypeInfo(type_fqn(jf, jt.qualname), jf, jt, type_node_id(jf, jt))
                by_qualname[jt.qualname] = info
                self.types.add(info)
                self.scopes[(jf.rel_path, jt.qualname)] = (info, None)
            for m in jf.methods:
                owner = by_qualname.get(m.owner)
                if owner is None:
                    continue
                owner.methods.setdefault(m.name, []).append(
                    MethodInfo(m, owner, method_node_id(jf, m)))
                self.scopes[(jf.rel_path, m.qualname)] = (owner, m)
        self._roots = frozenset(p.split(".", 1)[0] for p in self.packages if p)

    def enclosing_namespaces(self, file: JavaFile) -> list[str]:
        """Namespace của file và các namespace cha, gần trước: `A.B.C` -> `A.B.C`, `A.B`,
        `A`."""
        parts = file.package.split(".") if file.package else []
        return [".".join(parts[:i]) for i in range(len(parts), 0, -1)]

    @contextmanager
    def near(self, file: JavaFile) -> Iterator[None]:
        """Trong khối này, tra type theo FQN ưu tiên bản gần `file` nhất."""
        saved, self.types.near = self.types.near, file.rel_path
        try:
            yield
        finally:
            self.types.near = saved

    # --- type ---

    def resolve_type(self, name: str | None, file: JavaFile,
                     context: TypeInfo | None) -> TypeRef | None:
        """Tên kiểu như viết trong `file` (đã bỏ generic) -> TypeRef, hoặc None nếu không biết.
        Mảng (`Foo[]`) không có method của Foo nên là kiểu ngoài."""
        if not name:
            return None
        if name.endswith("]"):
            return TypeRef(name, False, "annotation")
        pf = self.platform
        if name in pf.primitives:
            return None
        if "." in name:
            first, rest = name.split(".", 1)
            if pf.nested_namespaces:
                # Namespace con tương đối: `Sub.Service` trong namespace `MyApp`.
                for ns in self.enclosing_namespaces(file):
                    if f"{ns}.{name}" in self.types:
                        return TypeRef(f"{ns}.{name}", True, "scope")
            if pf.lowercase_packages and first[:1].islower() and first not in pf.primitives:
                # Đoạn đầu viết thường là tên package (quy ước Java): `java.time.Instant` là tên
                # đầy đủ, không ghép với `import java.util.*` thành `java.util.java.time...`.
                return TypeRef(name, name in self.types, "import")
            head = self.resolve_type(first, file, context)
            if head is not None and head.in_repo:
                fqn = f"{head.fqn}.{rest}"
                return TypeRef(fqn, fqn in self.types, head.via)
            if pf.nested_namespaces and (first in pf.namespace_roots or first in self._roots):
                # `System.IO.File`, `MyApp.Config`: tên đầy đủ, không ghép với `using System;`
                # thành `System.System.IO.File`.
                return TypeRef(name, name in self.types, "import")
            if name in self.types:
                return TypeRef(name, True, "import")
            if head is not None:
                return TypeRef(f"{head.fqn}.{rest}", False, head.via)
            # Tên đầy đủ của type ngoài repo, ví dụ `java.util.List`.
            return TypeRef(name, False, "import")
        # Type lồng của type hiện tại và các type bao ngoài.
        t = context
        while t is not None:
            nested = f"{t.fqn}.{name}"
            if nested in self.types:
                return TypeRef(nested, True, "scope")
            if t.type.name == name:
                return TypeRef(t.fqn, True, "scope")
            t = self._outer(t)
        imported = file.imports.get(name)
        if imported is not None:
            return TypeRef(imported, imported in self.types, "import")
        same_package = f"{file.package}.{name}" if file.package else name
        if same_package in self.types:
            return TypeRef(same_package, True, "scope")
        for pkg in file.star_imports:
            candidate = f"{pkg}.{name}"
            if candidate in self.types:
                return TypeRef(candidate, True, "star_import")
        if name in pf.implicit_types:
            return TypeRef(f"{pf.implicit_prefix}.{name}", False, "builtin")
        external_star = [p for p in file.star_imports if p not in self.packages
                         and f"{p}" not in self.types]
        if external_star:
            # Có `import x.*` của thư viện ngoài: nhiều khả năng type đến từ đó.
            return TypeRef(f"{external_star[0]}.{name}", False, "star_import")
        return None

    def resolve_generic(self, name: str | None, args: tuple[str, ...], file: JavaFile,
                        context: TypeInfo | None, via: str) -> TypeRef | None:
        """Như `resolve_type`, kèm tham số generic (`args` là tên đã bỏ generic; "" là không
        biết) và gán `via`."""
        ref = self.resolve_type(name, file, context)
        if ref is None:
            return None
        resolved = tuple(self.resolve_type(a, file, context) if a else None for a in args)
        return TypeRef(ref.fqn, ref.in_repo, via, resolved)

    def _outer(self, t: TypeInfo) -> TypeInfo | None:
        if t.type.outer is None:
            return None
        with self.near(t.file):
            return self.types.get(type_fqn(t.file, t.type.outer))

    def supertypes(self, t: TypeInfo) -> tuple[list[TypeInfo], list[TypeRef]]:
        """Lớp cha và interface trực tiếp: (trong repo, ngoài repo). Lớp cha ngầm định
        `java.lang.Object` không được tính."""
        cached = self._supertypes.get(t.node_id)
        if cached is not None:
            return cached
        with self.near(t.file):
            found = self._supertypes_of(t)
        self._supertypes[t.node_id] = found
        return found

    def _supertypes_of(self, t: TypeInfo) -> tuple[list[TypeInfo], list[TypeRef]]:
        inside: list[TypeInfo] = []
        outside: list[TypeRef] = []
        names = ([t.type.superclass] if t.type.superclass else []) + t.type.interfaces
        outer = self._outer(t)
        for n in names:
            ref = self.resolve_type(n, t.file, outer)
            sup = self.types.get(ref.fqn) if ref is not None and ref.in_repo else None
            if sup is not None and sup is not t:
                inside.append(sup)
            else:
                outside.append(ref or TypeRef(n, False, "annotation"))
        if t.type.kind == "enum":
            outside.append(TypeRef(self.platform.enum_fqn, False, "builtin"))
        elif t.type.kind == "record" and self.platform.record_fqn is not None:
            outside.append(TypeRef(self.platform.record_fqn, False, "builtin"))
        return inside, outside

    def ancestors(self, t: TypeInfo) -> Iterator[TypeInfo]:
        """Type và mọi tổ tiên trong repo, theo chiều rộng, không lặp."""
        seen = {t.node_id}
        queue = [t]
        while queue:
            current = queue.pop(0)
            yield current
            for sup in self.supertypes(current)[0]:
                if sup.node_id not in seen:
                    seen.add(sup.node_id)
                    queue.append(sup)

    def external_ancestor(self, t: TypeInfo) -> TypeRef | None:
        """Tổ tiên ngoài repo đầu tiên (lớp cha hoặc interface), nếu có."""
        for a in self.ancestors(t):
            outside = self.supertypes(a)[1]
            if outside:
                return outside[0]
        return None

    def methods_named(self, t: TypeInfo, name: str) -> list[MethodInfo]:
        """Method tên `name` của type và tổ tiên trong repo. Method ghi đè (cùng chữ ký) chỉ
        lấy bản gần nhất."""
        cached = self._methods.get((t.node_id, name))
        if cached is not None:
            return cached
        out: list[MethodInfo] = []
        seen: set[tuple[str, ...]] = set()
        for a in self.ancestors(t):
            for mi in a.methods.get(name, []):
                if a is not t and mi.method.is_private:
                    continue  # method private của lớp cha không được kế thừa
                sig = signature(mi.method.params)
                if sig not in seen:
                    seen.add(sig)
                    out.append(mi)
        self._methods[(t.node_id, name)] = out
        return out

    def field_type(self, t: TypeInfo, name: str) -> TypeRef | None | bool:
        """Kiểu của field `name` trên type, tổ tiên trong repo, rồi type bao ngoài. False nếu
        không có field đó; None nếu có nhưng không biết kiểu."""
        current: TypeInfo | None = t
        while current is not None:
            for a in self.ancestors(current):
                if name in a.type.fields:
                    return self.resolve_generic(a.type.fields[name],
                                                a.type.field_args.get(name, ()), a.file, a,
                                                "annotation")
            current = self._outer(current)
        return False


class JavaResolver:
    def __init__(self, index: JavaIndex) -> None:
        self.index = index
        self.method_by_id: dict[str, MethodInfo] = {
            mi.node_id: mi for t in index.types.everything()
            for overloads in t.methods.values() for mi in overloads}
        # Đối số của lời gọi đang resolve (đặt trong `resolve`), để `_pick` lọc overload.
        self._args: tuple[tuple[Expr, ...], JavaFile, TypeInfo, JavaMethod | None] | None = None
        # Lời gọi đang resolve nằm trong khối `static {}` / `{}` (đặt trong `resolve`).
        self._in_init_block = False
        self._evaluating: set[int] = set()  # biến đang suy kiểu, xem `_value_type`

    def _locals(self, owner: TypeInfo, method: JavaMethod | None) -> dict[str, Local]:
        """Biến cục bộ nhìn thấy ở phạm vi lời gọi: của method; của khối `static {}` / `{}`
        nếu lời gọi nằm trong khối đó; còn lời gọi trong giá trị khởi tạo field thì không có
        biến cục bộ nào (biến của khối khởi tạo không được che field)."""
        if method is not None:
            return method.locals
        return owner.type.init_locals if self._in_init_block else _NO_LOCALS

    def _is_variable(self, name: str, owner: TypeInfo, method: JavaMethod | None) -> bool:
        """`name` là biến cục bộ, tham số hoặc field (kể cả khi không biết kiểu)."""
        if name in self._locals(owner, method):
            return True
        return self.index.field_type(owner, name) is not False

    # --- kiểu của biểu thức receiver ---

    def _head_in_repo(self, dotted: str, file: JavaFile, owner: TypeInfo) -> bool:
        """Một tiền tố của `dotted` là type trong repo: `Order.HELPER` hoặc viết đủ tên
        `com.app.Order.HELPER` (tiền tố `com`, `com.app` không phải type)."""
        parts = dotted.split(".")
        for i in range(1, len(parts)):
            head = self.index.resolve_type(".".join(parts[:i]), file, owner)
            if head is not None and head.in_repo:
                return True
        return False

    def type_of(self, expr: Expr, file: JavaFile, owner: TypeInfo,
                method: JavaMethod | None) -> TypeRef | Resolution | None:
        """TypeRef nếu biết kiểu, Resolution EXTERNAL nếu biểu thức nằm trên chuỗi gọi ra ngoài
        repo, None nếu không biết."""
        ix = self.index
        if expr.kind == THIS:
            return TypeRef(owner.fqn, True, "self")
        if expr.kind == SUPER:
            inside, outside = ix.supertypes(owner)
            sup = owner.type.superclass
            if sup is None:
                return TypeRef(ix.platform.object_fqn, False, "super")
            if inside and inside[0].type.kind != "interface":
                return TypeRef(inside[0].fqn, True, "super")
            return TypeRef(outside[0].fqn if outside else sup, False, "super")
        if expr.kind == NAME:
            return self._name_type(expr.name, file, owner, method)
        if expr.kind == FIELD:
            dotted = _dotted(expr)
            if dotted is not None and not self._is_variable(dotted.split(".")[0], owner,
                                                            method):
                # `Outer.Inner`, `java.util.Collections`: tên type, không phải biến.
                ref = ix.resolve_type(dotted, file, owner)
                # `Order.HELPER`: `Order` là type trong repo nhưng không có type lồng `HELPER`,
                # nên đây là field tĩnh (hoặc hằng enum); đi xuống phần tra field bên dưới.
                if ref is not None and (ref.in_repo or not self._head_in_repo(dotted, file,
                                                                              owner)):
                    return ref
            assert expr.target is not None
            base = self.type_of(expr.target, file, owner, method)
            if isinstance(base, Resolution):
                return base
            if base is None:
                return None
            if not base.in_repo or base.fqn not in ix.types:
                return Resolution(EXTERNAL, base.via, external_root=base.fqn)
            ftype = ix.field_type(ix.types[base.fqn], expr.name)
            if ftype is False:
                nested = f"{base.fqn}.{expr.name}"
                return TypeRef(nested, True, base.via) if nested in ix.types else None
            if not isinstance(ftype, TypeRef):
                return None
            return ftype.with_via(base.via if base.via != "self" else "annotation")
        if expr.kind == NEW:
            ref = ix.resolve_type(expr.name, file, owner)
            return None if ref is None else TypeRef(ref.fqn, ref.in_repo, "assigned")
        if expr.kind == TYPED:
            ref = ix.resolve_type(expr.name, file, owner)
            return None if ref is None else TypeRef(ref.fqn, ref.in_repo, "annotation")
        if expr.kind == CALL:
            # Lời gọi lồng dùng đối số của chính nó để chọn overload.
            saved, self._args = self._args, (expr.args, file, owner, method)
            try:
                res = self._method_call(expr.name, expr.target, expr.argc, file, owner, method)
            finally:
                self._args = saved
            if res.kind == EXTERNAL:
                known = self._library_return(expr, file, owner, method)
                if known is not None:
                    return known
                return Resolution(EXTERNAL, EXTERNAL_CHAIN, external_root=res.external_root)
            if res.reason == GENERATED_MEMBER and expr.argc == 0:
                return self._record_accessor_type(expr, file, owner, method)
            if res.kind != RESOLVED or res.callee_id is None:
                return None
            mi = self.method_by_id.get(res.callee_id)
            if mi is None or mi.method.return_type is None:
                return None
            return ix.resolve_generic(mi.method.return_type, mi.method.return_args,
                                      mi.owner.file, mi.owner, "annotation")
        return None

    def _record_accessor_type(self, expr: Expr, file: JavaFile, owner: TypeInfo,
                              method: JavaMethod | None) -> TypeRef | None:
        """`o.pet()` với `record Owner(Pet pet)`: accessor do compiler sinh trả về kiểu của
        thành phần `pet`, để chuỗi `o.pet().getName()` đi tiếp được."""
        ix = self.index
        record: TypeInfo | None
        if expr.target is None:
            # Gọi không qualifier: record bao gần nhất có thành phần này.
            record = owner
            while record is not None and expr.name not in record.type.record_components:
                record = ix._outer(record)
        else:
            base = self.type_of(expr.target, file, owner, method)
            record = (ix.types.get(base.fqn) if isinstance(base, TypeRef) and base.in_repo
                      else None)
        if record is None or expr.name not in record.type.record_components:
            return None
        ftype = ix.field_type(record, expr.name)
        return ftype if isinstance(ftype, TypeRef) else None

    def _library_return(self, expr: Expr, file: JavaFile, owner: TypeInfo,
                        method: JavaMethod | None) -> TypeRef | None:
        """Kiểu trả về của lời gọi ra ngoài repo, nếu `java_library` biết (theo tham số
        generic của receiver). None nếu không biết."""
        ix = self.index
        pf = ix.platform
        if expr.target is None:
            # `verify(mock)`, `requireNonNull(x)`: trả về kiểu của đối số đầu.
            cls = file.static_imports.get(expr.name)
            classes = [cls] if cls else list(file.static_star_imports)
            if expr.args and any((c.rsplit(".", 1)[-1], expr.name) in pf.returns_first_arg
                                 for c in classes):
                first = self.type_of(expr.args[0], file, owner, method)
                return first if isinstance(first, TypeRef) else None
            return None
        recv = self.type_of(expr.target, file, owner, method)
        if not isinstance(recv, TypeRef):
            return None
        if recv.in_repo and recv.fqn in ix.types:
            return self._spring_data_return(ix.types[recv.fqn], expr.name)
        if (recv.fqn.rsplit(".", 1)[-1], expr.name) in pf.returns_first_arg and expr.args:
            first = self.type_of(expr.args[0], file, owner, method)
            return first if isinstance(first, TypeRef) else None
        simple = recv.fqn.rsplit(".", 1)[-1]
        spec = pf.returns.get((simple, expr.name))
        if spec is None and "." in recv.fqn:
            spec = pf.returns.get((".".join(recv.fqn.rsplit(".", 2)[-2:]), expr.name))
        return _apply(spec, recv.args, recv) if spec is not None else None

    def _spring_data_return(self, t: TypeInfo, name: str) -> TypeRef | None:
        """Method thừa kế từ repository của Spring Data (`OwnerRepository extends
        JpaRepository<Owner, Integer>`): `findById` -> `Optional<Owner>`..."""
        spec = SPRING_DATA_RETURNS.get(name) if self.index.platform.spring_data else None
        if spec is None:
            return None
        for a in self.index.ancestors(t):
            for sup, sup_args in a.type.super_args.items():
                if sup.rsplit(".", 1)[-1] in SPRING_DATA_REPOSITORIES and sup_args:
                    args = tuple(self.index.resolve_type(x, a.file, a) if x else None
                                 for x in sup_args)
                    return _apply(spec, args, None)
        return None

    def _name_type(self, name: str, file: JavaFile, owner: TypeInfo,
                   method: JavaMethod | None) -> TypeRef | Resolution | None:
        """Biến cục bộ hoặc tham số, rồi field, rồi tên type (gọi static)."""
        ix = self.index
        local = self._locals(owner, method).get(name)
        if local is not None:
            if local.type is None:
                return self._value_type(local, file, owner, method)
            return ix.resolve_generic(local.type, local.args, file, owner, local.via)
        ftype = ix.field_type(owner, name)
        if ftype is not False:
            return ftype if isinstance(ftype, TypeRef) else None
        return ix.resolve_type(name, file, owner)

    def _value_type(self, local: Local, file: JavaFile, owner: TypeInfo,
                    method: JavaMethod | None) -> TypeRef | Resolution | None:
        """Kiểu của biến khai báo không ghi kiểu, suy từ biểu thức gán (`Local.value`). Chặn
        vòng (`var a = a.Next()`) bằng tập biến đang suy."""
        if local.value is None or id(local) in self._evaluating:
            return None
        self._evaluating.add(id(local))
        try:
            found = self.type_of(local.value, file, owner, method)
        finally:
            self._evaluating.discard(id(local))
        if isinstance(found, TypeRef):
            return found.with_via("assigned")
        return found

    # --- lời gọi ---

    def resolve(self, call: JavaCall, file: JavaFile) -> Resolution:
        self._in_init_block = call.init_block
        try:
            with self.index.near(file):
                return self._resolve(call, file)
        finally:
            self._in_init_block = False

    def _resolve(self, call: JavaCall, file: JavaFile) -> Resolution:
        scope = self.index.scopes.get((file.rel_path, call.scope))
        if scope is None:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_NAME)
        owner, method = scope
        self._args = (call.args, file, owner, method)
        try:
            if call.kind == CONSTRUCTOR_CALL:
                ref = self.index.resolve_type(call.name, file, owner)
                if ref is None:
                    return Resolution(UNRESOLVED, "", reason=UNKNOWN_TYPE)
                return self._constructor(ref, call.argc)
            if call.kind == THIS_CONSTRUCTOR:
                return self._constructor(TypeRef(owner.fqn, True, "self"), call.argc)
            if call.kind == SUPER_CONSTRUCTOR:
                sup = self.type_of(Expr(SUPER), file, owner, method)
                if not isinstance(sup, TypeRef):
                    return Resolution(UNRESOLVED, "super", reason=UNKNOWN_TYPE)
                return self._constructor(sup, call.argc)
            if call.receiver is None and call.anonymous_base is not None:
                found = self._in_anonymous(call, file, owner)
                if found is not None:
                    return found
            return self._method_call(call.name, call.receiver, call.argc, file, owner, method)
        finally:
            self._args = None

    def _in_anonymous(self, call: JavaCall, file: JavaFile,
                      owner: TypeInfo) -> Resolution | None:
        """`m()` trong `new T() {...}`: method của T (trong repo) trước method của class bao
        ngoài. T ngoài repo và class bao ngoài không có `m`: coi như method của T."""
        ref = self.index.resolve_type(call.anonymous_base, file, owner)
        if ref is None:
            return None
        info = self.index.types.get(ref.fqn) if ref.in_repo else None
        if info is not None:
            if self.index.methods_named(info, call.name):
                return self._on_type(info, call.name, call.argc, "self")
            return None
        t: TypeInfo | None = owner
        while t is not None:
            if self.index.methods_named(t, call.name):
                return None
            t = self.index._outer(t)
        return Resolution(EXTERNAL, "inherited_external", external_root=ref.fqn)

    def _arg_types(self) -> list[ArgType | None] | None:
        """Kiểu của các đối số của lời gọi đang resolve (None với đối số không biết kiểu)."""
        if self._args is None:
            return None
        args, file, owner, method = self._args
        if not args:
            return None
        self._args = None  # type_of bên dưới có thể resolve lời gọi lồng
        out: list[ArgType | None] = []
        try:
            for a in args:
                if a.kind == TYPED and (a.name in _BOXED or a.name in _CS_NUMBERS
                                        or a.name in ("null", "String", "Class")):
                    out.append(ArgType(a.name))
                    continue
                primitive = self._primitive_name(a, owner, method)
                if primitive is not None:
                    out.append(ArgType(primitive))
                    continue
                ref = self.type_of(a, file, owner, method)
                if not isinstance(ref, TypeRef):
                    out.append(None)
                    continue
                info = self.index.types.get(ref.fqn) if ref.in_repo else None
                simple = ref.fqn.rsplit(".", 1)[-1]
                if info is None:
                    out.append(ArgType(simple))
                else:
                    out.append(ArgType(simple, info,
                                       self.index.external_ancestor(info) is not None))
        finally:
            self._args = (args, file, owner, method)
        return out

    def _primitive_name(self, expr: Expr, owner: TypeInfo,
                        method: JavaMethod | None) -> str | None:
        """Kiểu nguyên thủy của biến hoặc field `x` (`int petId`), vì `resolve_type` không trả
        TypeRef cho kiểu nguyên thủy."""
        if expr.kind != NAME:
            return None
        locals_ = self._locals(owner, method)
        local = locals_.get(expr.name)
        if local is not None:
            return local.type if local.type in _BOXED or local.type in _CS_NUMBERS else None
        if expr.name in locals_:
            return None
        for a in self.index.ancestors(owner):
            if expr.name in a.type.fields:
                ftype = a.type.fields[expr.name]
                return ftype if ftype in _BOXED or ftype in _CS_NUMBERS else None
        return None

    def _constructor(self, ref: TypeRef, argc: int) -> Resolution:
        info = self.index.types.get(ref.fqn) if ref.in_repo else None
        if info is None:
            return Resolution(EXTERNAL, ref.via, external_root=ref.fqn)
        ctors = [mi for mi in info.methods.get("<init>", [])]
        if not ctors:
            # Constructor mặc định (hoặc constructor chuẩn của record): nối tới class.
            return Resolution(RESOLVED, ref.via, info.node_id, [info.node_id])
        return self._pick(ctors, argc, ref.via, info)

    def _by_arg_types(self, fit: list[MethodInfo]) -> list[MethodInfo]:
        """Lọc overload theo kiểu đối số đã biết. Không loại hết: nếu không overload nào khớp
        thì giữ nguyên danh sách."""
        arg_types = self._arg_types()
        if not arg_types:
            return fit
        ancestors: dict[str, set[str]] = {}
        for a in arg_types:
            if a is not None and a.info is not None and a.info.fqn not in ancestors:
                ancestors[a.info.fqn] = {t.type.name for t in self.index.ancestors(a.info)}
        typed = []
        for mi in fit:
            m = mi.method
            ok = True
            for i, a in enumerate(arg_types):
                param = m.params[min(i, len(m.params) - 1)] if m.params else "Object"
                anc = ancestors.get(a.info.fqn, set()) if a is not None and a.info else set()
                if not _compatible(param, a, m.type_params, anc):
                    ok = False
                    break
            if ok:
                typed.append(mi)
        return typed or fit

    def _same_types(self, mi: MethodInfo) -> bool:
        """Mọi đối số đã biết kiểu và trùng tên kiểu tham số (mảng vào varargs cùng phần tử
        cũng tính); số đối số bằng số tham số."""
        arg_types = self._arg_types()
        params = mi.method.params
        if not arg_types or len(arg_types) != len(params):
            return False
        return all(a is not None and (a.simple == p or _array_to_varargs(p, a.simple))
                   for p, a in zip(params, arg_types, strict=True))

    def _surely_applies(self, mi: MethodInfo) -> bool:
        """Mọi đối số của lời gọi đang resolve chắc chắn khớp tham số của `mi`."""
        arg_types = self._arg_types()
        m = mi.method
        if arg_types is None:
            return not m.params  # `f()`: bản không tham số áp dụng được
        for i, a in enumerate(arg_types):
            anc = ({t.type.name for t in self.index.ancestors(a.info)}
                   if a is not None and a.info is not None else set())
            if i >= len(m.params) or not _exact(m.params[i], a, m.type_params, anc):
                return False
        return True

    def _pick(self, methods: list[MethodInfo], argc: int, via: str,
              owner: TypeInfo) -> Resolution:
        fit = [mi for mi in methods if _arity_ok(mi.method, argc)]
        if len(fit) > 1:
            fit = self._by_arg_types(fit)
        if len(fit) > 1 and any(mi.method.min_params is not None for mi in fit):
            # C#: overload dùng đủ tham số (không phải điền giá trị mặc định) tốt hơn overload
            # phải điền: `Ordinalize(n, c)` chọn `(int, CultureInfo)` trước
            # `(int, CultureInfo, WordForm = ...)`.
            full = [mi for mi in fit if len(mi.method.params) == argc and not mi.method.varargs]
            fit = full or fit
        if len(fit) > 1:
            # `Object` là kiểu kém cụ thể nhất: `log("x")` với `log(Comparable)` và
            # `log(Object)` chọn bản đầu, khi biết chắc nó áp dụng được.
            specific = [mi for mi in fit if "Object" not in mi.method.params
                        and self._surely_applies(mi)]
            if specific and len(specific) < len(fit):
                fit = specific
        if len(fit) > 1:
            # Overload có kiểu tham số trùng đúng kiểu đối số là cụ thể nhất (JLS 15.12.2.5):
            # `log(arr)` với `String[] arr` chọn `log(String...)` chứ không phải `log(Object)`.
            same = [mi for mi in fit if self._same_types(mi)]
            if len(same) == 1:
                fit = same
        if len(fit) > 1 and any(mi.method.varargs for mi in fit):
            # JLS 15.12.2: overload số tham số cố định được xét trước overload varargs, nhưng
            # chỉ khi biết chắc nó áp dụng được; kiểu đối số không rõ thì giữ cả hai.
            fixed = [mi for mi in fit if not mi.method.varargs and self._surely_applies(mi)]
            fit = fixed or fit
        if len(fit) == 1:
            return Resolution(RESOLVED, via, fit[0].node_id, [fit[0].node_id])
        if len(fit) > 1:
            return Resolution(AMBIGUOUS, via, candidates=sorted(mi.node_id for mi in fit))
        if owner.type.kind == "record" and methods and methods[0].method.is_constructor \
                and argc == len(owner.type.record_components):
            return Resolution(RESOLVED, via, owner.node_id, [owner.node_id])
        # Không overload nào khớp số đối số: overload của lớp cha ngoài repo, hoặc của
        # `Object` (`toString()` khi class chỉ có `toString(boolean)`). Không nối vào overload
        # sai số đối số.
        name = methods[0].method.name if methods else ""
        pf = self.index.platform
        if not (methods and methods[0].method.is_constructor) and name in pf.object_methods:
            return Resolution(EXTERNAL, "inherited_external", external_root=pf.object_fqn)
        external = self.index.external_ancestor(owner)
        if external is not None:
            return Resolution(EXTERNAL, "inherited_external", external_root=external.fqn)
        return Resolution(UNRESOLVED, via, reason=UNKNOWN_METHOD)

    def _method_call(self, name: str, receiver: Expr | None, argc: int, file: JavaFile,
                     owner: TypeInfo, method: JavaMethod | None) -> Resolution:
        ix = self.index
        if receiver is None:
            return self._unqualified(name, argc, file, owner)
        rtype = self.type_of(receiver, file, owner, method)
        if isinstance(rtype, Resolution):
            return Resolution(EXTERNAL, rtype.via, external_root=rtype.external_root)
        if rtype is None:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
        if not rtype.in_repo or rtype.fqn not in ix.types:
            if rtype.in_repo:  # type lồng hoặc tên đầy đủ không tìm thấy
                return Resolution(UNRESOLVED, rtype.via, reason=UNKNOWN_RECEIVER)
            return Resolution(EXTERNAL, rtype.via, external_root=rtype.fqn)
        return self._on_type(ix.types[rtype.fqn], name, argc, rtype.via)

    def _on_type(self, t: TypeInfo, name: str, argc: int, via: str) -> Resolution:
        methods = self.index.methods_named(t, name)
        if methods:
            return self._pick(methods, argc, via, t)
        if name in t.type.record_components and argc == 0:
            return Resolution(UNRESOLVED, via, reason=GENERATED_MEMBER)
        pf = self.index.platform
        if t.type.kind == "enum" and name in pf.enum_methods:
            return Resolution(EXTERNAL, "inherited_external", external_root=pf.enum_fqn)
        if name in pf.object_methods:
            return Resolution(EXTERNAL, "inherited_external", external_root=pf.object_fqn)
        if _lombok_generated(self.index, t, name):
            return Resolution(UNRESOLVED, via, reason=GENERATED_MEMBER)
        external = self.index.external_ancestor(t)
        if external is not None:
            return Resolution(EXTERNAL, "inherited_external", external_root=external.fqn)
        return Resolution(UNRESOLVED, via, reason=UNKNOWN_METHOD)

    def _unqualified(self, name: str, argc: int, file: JavaFile,
                     owner: TypeInfo) -> Resolution:
        ix = self.index
        t: TypeInfo | None = owner
        while t is not None:
            if ix.methods_named(t, name):
                return self._on_type(t, name, argc, "self")
            if argc == 0 and name in t.type.record_components:
                # `pet()` trong `record Owner(Pet pet)`: accessor do compiler sinh, không phải
                # method của `java.lang.Record`; `type_of` đi tiếp qua kiểu của thành phần.
                return Resolution(UNRESOLVED, "self", reason=GENERATED_MEMBER)
            t = ix._outer(t)
        static_owner = file.static_imports.get(name)
        if static_owner is not None:
            info = ix.types.get(static_owner)
            if info is not None:
                return self._on_type(info, name, argc, "import")
            return Resolution(EXTERNAL, "import", external_root=static_owner)
        for cls in file.static_star_imports:
            info = ix.types.get(cls)
            if info is not None and ix.methods_named(info, name):
                return self._on_type(info, name, argc, "star_import")
        external_static = [c for c in file.static_star_imports if c not in ix.types]
        if external_static:
            return Resolution(EXTERNAL, "star_import", external_root=external_static[0])
        if name in ix.platform.object_methods:
            return Resolution(EXTERNAL, "inherited_external",
                              external_root=ix.platform.object_fqn)
        if _lombok_generated(ix, owner, name):
            return Resolution(UNRESOLVED, "self", reason=GENERATED_MEMBER)
        t = owner
        while t is not None:
            external = ix.external_ancestor(t)
            if external is not None:
                return Resolution(EXTERNAL, "inherited_external", external_root=external.fqn)
            t = ix._outer(t)
        return Resolution(UNRESOLVED, "", reason=UNKNOWN_NAME)

    # --- tham chiếu method `X::m` ---

    def resolve_reference(self, receiver: Expr, name: str, file: JavaFile,
                          scope: str, init_block: bool = False) -> str | None:
        """Node method được tham chiếu, chỉ khi type có đúng một method tên đó."""
        self._in_init_block = init_block
        try:
            with self.index.near(file):
                return self._reference(receiver, name, file, scope)
        finally:
            self._in_init_block = False

    def _reference(self, receiver: Expr, name: str, file: JavaFile,
                   scope: str) -> str | None:
        found = self.index.scopes.get((file.rel_path, scope))
        if found is None:
            return None
        owner, method = found
        rtype = self.type_of(receiver, file, owner, method)
        if not isinstance(rtype, TypeRef) or not rtype.in_repo:
            return None
        info = self.index.types.get(rtype.fqn)
        if info is None:
            return None
        if name == "<init>":
            # `Foo::new`: constructor duy nhất; không khai báo constructor thì không có node.
            ctors = info.methods.get(name, [])
            return ctors[0].node_id if len(ctors) == 1 else None
        methods = self.index.methods_named(info, name)
        return methods[0].node_id if len(methods) == 1 else None


def _apply(spec: Spec, args: tuple[TypeRef | None, ...],
           receiver: TypeRef | None) -> TypeRef | None:
    """Kiểu trả về theo `spec` của `java_library`. via là "annotation": kiểu suy từ tham số
    generic đã khai báo."""
    if spec[0] == "self":
        return receiver.with_via("annotation") if receiver is not None else None
    if spec[0] == "arg":
        i = int(spec[1])
        arg = args[i] if i < len(args) else None
        return arg.with_via("annotation") if arg is not None else None
    if spec[0] == "wrap":
        i = int(spec[2])
        arg = args[i] if i < len(args) else None
        return TypeRef(str(spec[1]), False, "annotation", (arg,))
    return None


def _dotted(expr: Expr) -> str | None:
    """`a.b.c` nếu biểu thức chỉ gồm tên nối bằng dấu chấm."""
    parts: list[str] = []
    e: Expr | None = expr
    while e is not None and e.kind == FIELD:
        parts.append(e.name)
        e = e.target
    if e is None or e.kind != NAME:
        return None
    parts.append(e.name)
    return ".".join(reversed(parts))


def _lombok_generated(index: JavaIndex, t: TypeInfo, name: str) -> bool:
    if not index.platform.lombok:
        return False
    for a in index.ancestors(t):
        if any(ann.rsplit(".", 1)[-1] in LOMBOK_ANNOTATIONS for ann in a.type.annotations):
            return name.startswith(_LOMBOK_PREFIXES) or name in a.type.fields
    return False
