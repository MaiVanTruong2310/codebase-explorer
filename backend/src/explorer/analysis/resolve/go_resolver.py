"""Resolve lời gọi Go tới hàm, method trong repo (giai đoạn 1, `docs/design/go-plan.md`).

Package là (thư mục, tên package): `package x` và `package x_test` cùng thư mục là hai package.
Thứ tự resolve một lời gọi:

1. `F()`: tên cục bộ (biến kiểu hàm) thì không thành cạnh (`func_value`); hàm của package
   hiện tại hoặc package import bằng `.` (`via = "scope"`); kiểu (`T(x)`) là ép kiểu, không
   phải lời gọi (`conversion`); hàm và kiểu dựng sẵn là external `builtin`.
2. `pkg.F()` với `pkg` là tên import: package trong repo (`via = "import"`), ngoài repo là
   external với `external_root` là import path.
3. `x.M()`: suy kiểu `x` (tham số, receiver, `var x T`, `x := T{}`/`&T{}`/`new(T)`/`F()`,
   field, `range`, type assertion, type switch), rồi tìm method trong method set của kiểu, kể cả
   method được đẩy lên từ field nhúng (G6). `T.M(x)` (method expression) cũng được nhận.
   Kiểu là interface: cạnh tới method khai báo trong interface. Không đoán theo tên khi không
   biết kiểu receiver (G8, `reason = "unknown_receiver"`).
4. Một tên có nhiều định nghĩa trong cùng package (file theo hệ điều hành, build tag) thì lời
   gọi trỏ tới mọi bản, `via = "build_variant"` (G4). Biết được hệ điều hành của file gọi
   (hậu tố `_linux.go`, hoặc `//go:build` chỉ cho phép một hệ điều hành) thì bỏ các bản mà
   hậu tố hoặc `//go:build` loại trừ hệ điều hành đó (`narrow_variants`).

`via` theo danh sách chung (`confidence.py`): `scope`, `import`, `self` (receiver của method
đang xét) là high; `annotation` (kiểu khai báo của tham số, biến, field), `assigned` (kiểu suy
từ giá trị), `method_expr`, `build_variant` là medium. Receiver là kết quả của lời gọi ra ngoài
repo hoặc field của kiểu ngoài repo thì lời gọi là external với `via = "external_chain"`.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from ..parsing.go.model import (
    E_ADDR,
    E_ASSERT,
    E_CALL,
    E_COMPOSITE,
    E_CONVERT,
    E_FUNC,
    E_INDEX,
    E_NAME,
    E_RECV,
    E_SELECT,
    Binding,
    Expr,
    GoFile,
    GoFunc,
    GoTypeDecl,
    GoVar,
    TChan,
    TMap,
    TName,
    TSlice,
    TStruct,
    TypeExpr,
)
from .call_resolver import EXTERNAL, RESOLVED, UNRESOLVED, Resolution
from .go_library import ELEM_OF_ARG, SAME_AS_ARG, generic_result
from .go_modules import GoModules

UNKNOWN_RECEIVER = "unknown_receiver"
UNKNOWN_METHOD = "unknown_method"  # kiểu trong repo nhưng không có method tên này
UNKNOWN_NAME = "unknown_name"  # tên không phải hàm, kiểu, biến hay import nào đã biết
FUNC_VALUE = "func_value"  # gọi qua biến, field hoặc phần tử kiểu hàm
CONVERSION = "conversion"  # `T(x)`: ép kiểu, không chạy code
MISSING_PACKAGE = "missing_package"  # import path thuộc module của repo nhưng không có thư mục

VIA_BUILD_VARIANT = "build_variant"
EXTERNAL_CHAIN = "external_chain"
BUILTIN = "builtin"

BUILTIN_FUNCS = frozenset({
    "append", "cap", "clear", "close", "complex", "copy", "delete", "imag", "len", "make",
    "max", "min", "new", "panic", "print", "println", "real", "recover"})
BUILTIN_TYPES = frozenset({
    "any", "bool", "byte", "comparable", "complex64", "complex128", "error", "float32",
    "float64", "int", "int8", "int16", "int32", "int64", "rune", "string", "uint", "uint8",
    "uint16", "uint32", "uint64", "uintptr"})
# Interface ngoài repo hay được nhúng vào interface của repo: tên method mà chúng yêu cầu.
KNOWN_INTERFACES: dict[str, frozenset[str]] = {
    "error": frozenset({"Error"}),
    "fmt.Stringer": frozenset({"String"}),
    "io.Reader": frozenset({"Read"}),
    "io.Writer": frozenset({"Write"}),
    "io.Closer": frozenset({"Close"}),
    "io.ReadCloser": frozenset({"Read", "Close"}),
    "io.WriteCloser": frozenset({"Write", "Close"}),
    "io.ReadWriter": frozenset({"Read", "Write"}),
    "io.ReadWriteCloser": frozenset({"Read", "Write", "Close"}),
    "sort.Interface": frozenset({"Len", "Less", "Swap"}),
    "net/http.Handler": frozenset({"ServeHTTP"}),
    "encoding/json.Marshaler": frozenset({"MarshalJSON"}),
    "encoding/json.Unmarshaler": frozenset({"UnmarshalJSON"}),
}
# GOOS trong hậu tố tên file (`x_linux.go`, `x_linux_amd64.go`, `x_windows_test.go`).
GOOS = frozenset({
    "aix", "android", "darwin", "dragonfly", "freebsd", "hurd", "illumos", "ios", "js",
    "linux", "nacl", "netbsd", "openbsd", "plan9", "solaris", "wasip1", "windows", "zos"})
_TEST_NAME = re.compile(r"^(Test|Benchmark|Fuzz|Example)([^a-z].*)?$")
_MAX_DEPTH = 24

PkgKey = tuple[str, str]  # (thư mục, tên package)


def node_id(rel_path: str, qualname: str) -> str:
    return f"{rel_path}::{qualname}"


def is_test_func(fn: GoFunc) -> bool:
    """`TestXxx`, `BenchmarkXxx`, `FuzzXxx`, `ExampleXxx` (chữ sau tiền tố không viết thường),
    không phải `TestMain`. Chỉ có ý nghĩa trong file `_test.go`."""
    return fn.receiver is None and fn.name != "TestMain" and bool(_TEST_NAME.match(fn.name))


def default_aliases(import_path: str) -> set[str]:
    """Tên package có thể của một import ngoài repo khi không có alias: phần cuối của path,
    bỏ hậu tố phiên bản (`/v2`, `.v3`) và tiền tố/hậu tố `go-`/`-go`; tên có `-` thì thử cả
    phần đầu và phần cuối (`perf-utils` có package `perf`). Chỉ dùng để biết một tên là package
    ngoài repo, nên đoán dư không tạo cạnh sai."""
    segs = import_path.split("/")
    last = segs[-1]
    if re.fullmatch(r"v\d+", last) and len(segs) > 1:
        last = segs[-2]
    last = re.sub(r"\.v\d+$", "", last)
    out = {last, re.sub(r"^go-|-go$", "", last)}
    if "-" in last:
        out.update((last.rsplit("-", 1)[-1], last.split("-", 1)[0]))
    out.add(last.replace("-", "_").replace(".", "_"))
    return {a for a in out if a}


@dataclass(eq=False)
class TypeInfo:
    pkg: PkgKey
    name: str
    decls: list[tuple[GoFile, GoTypeDecl]] = field(default_factory=list)
    methods: dict[str, list[tuple[GoFile, GoFunc]]] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return self.decls[0][1].kind

    def node_ids(self) -> list[str]:
        return [node_id(f.rel_path, d.name) for f, d in self.decls]


@dataclass(eq=False)
class Package:
    key: PkgKey
    files: list[GoFile] = field(default_factory=list)
    funcs: dict[str, list[tuple[GoFile, GoFunc]]] = field(default_factory=dict)
    types: dict[str, TypeInfo] = field(default_factory=dict)
    vars: dict[str, list[tuple[GoFile, GoVar]]] = field(default_factory=dict)


# Kiểu đã resolve.
@dataclass(frozen=True, eq=False)
class Named:
    info: TypeInfo


@dataclass(frozen=True)
class External:
    name: str  # `net/http.Client`, hoặc tên kiểu dựng sẵn (`string`)
    # Kiểu ước lượng: kết quả của lời gọi ra ngoài repo, hoặc field của kiểu ngoài repo. Hàm
    # generic của thư viện (`slices.Clone(xs)`) có thể trả kiểu trong repo, nên đây là ước
    # lượng như `external_chain` của Java.
    chain: bool = False


@dataclass(frozen=True, eq=False)
class Slice:
    elem: RType | None


@dataclass(frozen=True, eq=False)
class MapT:
    key: RType | None
    value: RType | None


@dataclass(frozen=True, eq=False)
class Chan:
    elem: RType | None


@dataclass(frozen=True, eq=False)
class FuncT:
    results: tuple[RType | None, ...]


@dataclass(frozen=True, eq=False)
class Multi:
    """Nhiều giá trị trả về."""

    items: tuple[RType | None, ...]


@dataclass(frozen=True, eq=False)
class StructT:
    """Struct không tên; kiểu field resolve khi cần trong file khai báo."""

    fields: tuple[tuple[str, TypeExpr | None], ...]
    file: GoFile
    fn: GoFunc | None


RType = Named | External | Slice | MapT | Chan | FuncT | Multi | StructT


@dataclass(frozen=True)
class _Import:
    path: str
    pkg: Package | None  # None: ngoài repo hoặc thư mục không có package
    internal: bool  # thuộc một module của repo


@dataclass
class _Ctx:
    file: GoFile
    fn: GoFunc | None
    line: int
    col: int = 0


@dataclass
class Lookup:
    """Kết quả tra đích của một lời gọi, dùng chung cho resolve và suy kiểu trả về."""

    targets: list[tuple[GoFile, GoFunc]] = field(default_factory=list)
    via: str = ""
    reason: str = ""
    external: str = ""  # external_root khi lời gọi ra ngoài repo
    type: RType | None = None  # kiểu khi là ép kiểu hoặc gọi qua giá trị kiểu hàm


class GoResolver:
    def __init__(self, files: list[GoFile], modules: GoModules) -> None:
        self.modules = modules
        self.packages: dict[PkgKey, Package] = {}
        self.by_dir: dict[str, list[Package]] = defaultdict(list)
        self.file_pkg: dict[str, Package] = {}
        for f in files:
            d = f.rel_path.rpartition("/")[0]
            key = (d, f.package)
            pkg = self.packages.get(key)
            if pkg is None:
                pkg = self.packages[key] = Package(key)
                self.by_dir[d].append(pkg)
            pkg.files.append(f)
            self.file_pkg[f.rel_path] = pkg
            for t in f.types:
                info = pkg.types.get(t.name)
                if info is None:
                    info = pkg.types[t.name] = TypeInfo(key, t.name)
                info.decls.append((f, t))
            for v in f.vars:
                pkg.vars.setdefault(v.name, []).append((f, v))
        for f in files:
            pkg = self.file_pkg[f.rel_path]
            for fn in f.funcs:
                if fn.receiver is None:
                    if fn.name not in ("init", "_"):
                        pkg.funcs.setdefault(fn.name, []).append((f, fn))
                    continue
                info = pkg.types.get(fn.receiver)
                if info is not None:
                    info.methods.setdefault(fn.name, []).append((f, fn))
        self._imports: dict[str, dict[str, _Import]] = {}
        self._dots: dict[str, list[Package]] = {}
        self._binding_cache: dict[int, RType | None] = {}
        self._active: set[int] = set()

    # --- package và import --------------------------------------------------------------------

    def package_of(self, f: GoFile) -> Package:
        return self.file_pkg[f.rel_path]

    def package_at(self, import_path: str) -> tuple[Package | None, bool]:
        """Package trong repo của một import path và cờ "thuộc module của repo"."""
        d = self.modules.dir_for(import_path)
        if d is None:
            return None, False
        pkgs = [p for p in self.by_dir.get(d, []) if not p.key[1].endswith("_test")]
        return (pkgs[0] if pkgs else None), True

    def imports(self, f: GoFile) -> dict[str, _Import]:
        """Tên dùng trong file -> package được import."""
        cached = self._imports.get(f.rel_path)
        if cached is not None:
            return cached
        out: dict[str, _Import] = {}
        dots: list[Package] = []
        for imp in f.imports:
            pkg, internal = self.package_at(imp.path)
            if imp.alias == "_":
                continue
            if imp.alias == ".":
                if pkg is not None:
                    dots.append(pkg)
                continue
            entry = _Import(imp.path, pkg, internal)
            if imp.alias:
                out[imp.alias] = entry
            elif pkg is not None:
                out[pkg.key[1]] = entry
            else:
                for alias in default_aliases(imp.path):
                    out.setdefault(alias, entry)
        self._imports[f.rel_path] = out
        self._dots[f.rel_path] = dots
        return out

    def _scope_pkgs(self, f: GoFile) -> list[Package]:
        self.imports(f)
        return [self.package_of(f), *self._dots[f.rel_path]]

    def _pkg_func(self, f: GoFile, name: str) -> list[tuple[GoFile, GoFunc]]:
        for pkg in self._scope_pkgs(f):
            if name in pkg.funcs:
                return pkg.funcs[name]
        return []

    def _pkg_type(self, f: GoFile, name: str) -> TypeInfo | None:
        for pkg in self._scope_pkgs(f):
            if name in pkg.types:
                return pkg.types[name]
        return None

    def _pkg_var(self, f: GoFile, name: str) -> tuple[GoFile, GoVar] | None:
        for pkg in self._scope_pkgs(f):
            if name in pkg.vars:
                return pkg.vars[name][0]
        return None

    # --- kiểu ----------------------------------------------------------------------------------

    def resolve_type(self, t: TypeExpr | None, f: GoFile, fn: GoFunc | None,
                     depth: int = 0) -> RType | None:
        if t is None or depth > _MAX_DEPTH:
            return None
        if isinstance(t, TName):
            if t.pkg is None:
                if fn is not None and t.name in fn.type_params:
                    return None
                info = self._pkg_type(f, t.name)
                if info is not None:
                    return self._named(info, depth)
                return External(t.name) if t.name in BUILTIN_TYPES else None
            imp = self.imports(f).get(t.pkg)
            if imp is None:
                return None
            if imp.pkg is None:
                return None if imp.internal else External(f"{imp.path}.{t.name}")
            info = imp.pkg.types.get(t.name)
            return self._named(info, depth) if info is not None else None
        if isinstance(t, TSlice):
            return Slice(self.resolve_type(t.elem, f, fn, depth + 1))
        if isinstance(t, TMap):
            return MapT(self.resolve_type(t.key, f, fn, depth + 1),
                        self.resolve_type(t.value, f, fn, depth + 1))
        if isinstance(t, TChan):
            return Chan(self.resolve_type(t.elem, f, fn, depth + 1))
        if isinstance(t, TStruct):
            return StructT(t.fields, f, fn)
        return FuncT(tuple(self.resolve_type(r, f, fn, depth + 1) for r in t.results))

    def _named(self, info: TypeInfo, depth: int) -> RType | None:
        """Alias (`type A = B`) được thay bằng kiểu đích."""
        f, decl = info.decls[0]
        if decl.kind == "alias":
            return self.resolve_type(decl.underlying, f, None, depth + 1)
        return Named(info)

    def underlying(self, t: RType | None, depth: int = 0) -> RType | None:
        """Kiểu nền của `type X []T`, `type H func()`; kiểu khác giữ nguyên."""
        while isinstance(t, Named) and t.info.kind == "other" and depth < _MAX_DEPTH:
            f, decl = t.info.decls[0]
            t = self.resolve_type(decl.underlying, f, None)
            depth += 1
        return t

    def _local(self, ctx: _Ctx, name: str) -> Binding | None:
        if ctx.fn is None:
            return None
        best: Binding | None = None
        for b in ctx.fn.bindings:
            visible = (b.line, b.col) <= (ctx.line, ctx.col) and ctx.line <= b.end
            if b.name == name and visible and (
                    best is None or (b.line, b.col) >= (best.line, best.col)):
                best = b
        return best

    def binding_type(self, b: Binding, ctx: _Ctx) -> RType | None:
        key = id(b)
        if key in self._binding_cache:
            return self._binding_cache[key]
        if key in self._active:
            return None
        self._active.add(key)
        try:
            out = self._binding_type(b, ctx)
        finally:
            self._active.discard(key)
        self._binding_cache[key] = out
        return out

    def _binding_type(self, b: Binding, ctx: _Ctx) -> RType | None:
        if b.type is not None:
            return self.resolve_type(b.type, ctx.file, ctx.fn)
        if b.value is None:
            return None
        vt = self.type_of(b.value, _Ctx(ctx.file, ctx.fn, b.vline or b.line, b.vcol))
        if b.range:
            u = self.underlying(vt)
            if isinstance(u, Slice):
                return External("int") if b.index == 0 else u.elem
            if isinstance(u, MapT):
                return u.key if b.index == 0 else u.value
            if isinstance(u, Chan):
                return u.elem if b.index == 0 else None
            return _element(u)
        if isinstance(vt, External) and vt.chain:
            return vt  # `a, err := ext.F()`: mọi giá trị đều là kiểu ngoài repo (ước lượng)
        if isinstance(vt, Multi):
            i = max(b.index, 0)
            return vt.items[i] if i < len(vt.items) else None
        return vt if b.index <= 0 else None

    def _var_type(self, f: GoFile, v: GoVar) -> RType | None:
        b = Binding(v.name, 0, 0, v.type, v.value, v.index)
        key = id(v)
        if key in self._binding_cache:
            return self._binding_cache[key]
        if key in self._active:
            return None
        self._active.add(key)
        try:
            out = self._binding_type(b, _Ctx(f, None, 0))
        finally:
            self._active.discard(key)
        self._binding_cache[key] = out
        return out

    def type_of(self, e: Expr | None, ctx: _Ctx, depth: int = 0) -> RType | None:
        if e is None or depth > _MAX_DEPTH:
            return None
        k = e.kind
        if k == E_NAME:
            b = self._local(ctx, e.name)
            if b is not None:
                return self.binding_type(b, ctx)
            pv = self._pkg_var(ctx.file, e.name)
            return self._var_type(*pv) if pv is not None else None
        if k == E_SELECT:
            base = e.base
            if base is not None and base.kind == E_NAME and self._is_package_name(base.name,
                                                                                  ctx):
                imp = self.imports(ctx.file)[base.name]
                if imp.pkg is None:
                    return None if imp.internal else External(f"{imp.path}.{e.name}")
                if e.name in imp.pkg.vars:
                    return self._var_type(*imp.pkg.vars[e.name][0])
                funcs = imp.pkg.funcs.get(e.name)
                return self._func_value(funcs[0]) if funcs else None
            return self._member_type(self.type_of(base, ctx, depth + 1), e.name)
        if k == E_CALL:
            base = e.base
            generic = self._library_generic(base, ctx)
            if generic is not None:
                arg = self.type_of(e.args[0] if e.args else None, ctx, depth + 1)
                if generic == SAME_AS_ARG:
                    return arg
                if generic == ELEM_OF_ARG:
                    u = self.underlying(arg)
                    return u.elem if isinstance(u, Slice) else None
                return arg if isinstance(arg, FuncT) else None
            if base is not None and base.kind == E_NAME and self._local(ctx, base.name) is None:
                if base.name in ("new", "make"):
                    return self.resolve_type(e.type, ctx.file, ctx.fn)
                if base.name == "append":
                    return self.type_of(e.args[0] if e.args else None, ctx, depth + 1)
            look = self.lookup(base, ctx, depth + 1)
            if look.targets:
                tf, tfn = look.targets[0]
                results = tuple(self.resolve_type(r, tf, tfn) for r in tfn.results)
                return _pack(results)
            if isinstance(look.type, FuncT):
                return _pack(look.type.results)
            if look.reason == CONVERSION or look.via == BUILTIN:
                return look.type
            if look.external:
                return External(look.external, chain=True)
            return None
        if k in (E_CONVERT, E_COMPOSITE, E_ASSERT, E_FUNC):
            return self.resolve_type(e.type, ctx.file, ctx.fn)
        if k == E_ADDR:
            return self.type_of(e.base, ctx, depth + 1)
        if k == E_RECV:
            u = self.underlying(self.type_of(e.base, ctx, depth + 1))
            return u.elem if isinstance(u, Chan) else _element(u)
        if k == E_INDEX:
            u = self.underlying(self.type_of(e.base, ctx, depth + 1))
            if isinstance(u, Slice):
                return u.elem
            if isinstance(u, MapT):
                return u.value
            return _element(u)
        return None

    def _library_generic(self, callee: Expr | None, ctx: _Ctx) -> str | None:
        """`slices.Clone`, `sync.OnceValue`...: hàm generic của thư viện chuẩn có trong
        `go_library.py`."""
        if callee is None or callee.kind != E_SELECT or callee.base is None:
            return None
        base = callee.base
        if base.kind != E_NAME or not self._is_package_name(base.name, ctx):
            return None
        imp = self.imports(ctx.file)[base.name]
        if imp.pkg is not None or imp.internal:
            return None
        return generic_result(imp.path, callee.name)

    def _func_value(self, target: tuple[GoFile, GoFunc]) -> FuncT:
        f, fn = target
        return FuncT(tuple(self.resolve_type(r, f, fn) for r in fn.results))

    def _member_type(self, t: RType | None, name: str) -> RType | None:
        """Kiểu của `x.name`: field (kể cả qua field nhúng), hoặc method dùng như giá trị.
        Thành viên của kiểu ngoài repo là kiểu ngoài repo (ước lượng)."""
        if isinstance(t, External):
            return External(f"{t.name}.{name}", chain=True)
        if isinstance(t, StructT):
            return self._struct_field(t, name)
        if not isinstance(t, Named):
            return None
        found = self._field(t.info, name)
        if found is not None:
            return found
        methods, has_external = self.methods(t.info, name)
        if methods:
            return self._func_value(methods[0])
        if has_external:
            # Không có trong repo mà kiểu có field nhúng ngoài repo (`TestHub` nhúng
            # `*tests.TestApp`): thành viên được đẩy lên từ kiểu ngoài.
            ext = self.external_embeds(t.info)
            return External(f"{ext[0] if ext else t.info.name}.{name}", chain=True)
        return None

    def _struct_field(self, t: StructT, name: str) -> RType | None:
        for fname, ftype in t.fields:
            if fname == name:
                return self.resolve_type(ftype, t.file, t.fn)
        return None

    def _field(self, info: TypeInfo, name: str) -> RType | None:
        seen: set[int] = set()
        level = [info]
        for _ in range(_MAX_DEPTH):
            nxt: list[TypeInfo] = []
            for ti in level:
                if id(ti) in seen:
                    continue
                seen.add(id(ti))
                # Kiểu khai báo lại theo hệ điều hành (G4): tìm trong mọi bản.
                for f, decl in ti.decls:
                    for fname, ftype in decl.fields:
                        if fname == name:
                            return self.resolve_type(ftype, f, None)
                nxt += self.embedded(ti)
            if not nxt:
                return None
            level = nxt
        return None

    def embedded(self, info: TypeInfo) -> list[TypeInfo]:
        out: list[TypeInfo] = []
        for f, decl in info.decls:
            for e in decl.embeds:
                t = self.resolve_type(e, f, None)
                if isinstance(t, Named) and t.info not in out:
                    out.append(t.info)
        return out

    def external_embeds(self, info: TypeInfo) -> list[str]:
        out: list[str] = []
        for f, decl in info.decls:
            for e in decl.embeds:
                t = self.resolve_type(e, f, None)
                if isinstance(t, External) and t.name not in out:
                    out.append(t.name)
        return out

    def methods(self, info: TypeInfo, name: str) -> tuple[list[tuple[GoFile, GoFunc]], bool]:
        """Method `name` gần nhất trong method set của kiểu (method khai báo trên kiểu, method
        của interface, rồi method được đẩy lên từ field nhúng theo độ sâu). Cờ thứ hai: trên
        đường tìm có field nhúng là kiểu ngoài repo (method có thể nằm ở đó)."""
        seen: set[int] = set()
        level = [info]
        has_external = False
        for _ in range(_MAX_DEPTH):
            hits: list[tuple[GoFile, GoFunc]] = []
            nxt: list[TypeInfo] = []
            for ti in level:
                if id(ti) in seen:
                    continue
                seen.add(id(ti))
                hits += ti.methods.get(name, [])
                for f, decl in ti.decls:
                    hits += [(f, m) for m in decl.methods if m.name == name]
                nxt += self.embedded(ti)
                has_external = has_external or bool(self.external_embeds(ti))
            if hits:
                return hits, has_external
            if not nxt:
                break
            level = nxt
        return [], has_external

    # --- lời gọi ------------------------------------------------------------------------------

    def _is_package_name(self, name: str, ctx: _Ctx) -> bool:
        """`name` là tên import (không bị biến cục bộ hay biến package che)."""
        if self._local(ctx, name) is not None:
            return False
        return name in self.imports(ctx.file)

    def lookup(self, callee: Expr | None, ctx: _Ctx, depth: int = 0) -> Lookup:
        if callee is None:
            return Lookup(reason=UNKNOWN_NAME)
        k = callee.kind
        if k == E_NAME:
            return self._lookup_name(callee.name, ctx)
        if k == E_SELECT:
            return self._lookup_select(callee, ctx, depth)
        if k == E_INDEX and callee.base is not None and callee.base.kind in (E_NAME, E_SELECT):
            # `NewSet[string]()`, `pkg.New[int]()`: grammar đọc đối số kiểu như chỉ số. Gốc là
            # hàm thì đây là khởi tạo hàm generic; gốc là biến (slice, map hàm) thì giữ
            # `func_value` như cũ.
            inner = self.lookup(callee.base, ctx, depth + 1)
            if inner.targets or (inner.external and inner.via == "import"):
                return inner
        t = self.underlying(self.type_of(callee, ctx, depth + 1))
        return Lookup(reason=FUNC_VALUE, type=t if isinstance(t, FuncT) else None)

    def _lookup_name(self, name: str, ctx: _Ctx) -> Lookup:
        b = self._local(ctx, name)
        if b is not None:
            t = self.underlying(self.binding_type(b, ctx))
            return Lookup(reason=FUNC_VALUE, type=t if isinstance(t, FuncT) else None)
        targets = self._pkg_func(ctx.file, name)
        if targets:
            return Lookup(targets, "scope")
        info = self._pkg_type(ctx.file, name)
        if info is not None:
            return Lookup(reason=CONVERSION, type=self._named(info, 0))
        pv = self._pkg_var(ctx.file, name)
        if pv is not None:
            t = self.underlying(self._var_type(*pv))
            return Lookup(reason=FUNC_VALUE, type=t if isinstance(t, FuncT) else None)
        if name in BUILTIN_FUNCS:
            return Lookup(via=BUILTIN, external=BUILTIN)
        if name in BUILTIN_TYPES:
            return Lookup(via=BUILTIN, external=BUILTIN, type=External(name))
        return Lookup(reason=UNKNOWN_NAME)

    def _lookup_select(self, callee: Expr, ctx: _Ctx, depth: int) -> Lookup:
        base, name = callee.base, callee.name
        if base is not None and base.kind == E_NAME:
            b = self._local(ctx, base.name)
            if b is None and base.name in self.imports(ctx.file):
                return self._lookup_package(self.imports(ctx.file)[base.name], name)
            if b is None:
                info = self._pkg_type(ctx.file, base.name)
                pv = self._pkg_var(ctx.file, base.name)
                if info is not None and pv is None:
                    methods, _ = self.methods(info, name)
                    if methods:
                        return Lookup(methods, "method_expr")
                    return Lookup(reason=UNKNOWN_METHOD)
                if pv is not None:
                    via = "annotation" if pv[1].type is not None else "assigned"
                    return self._on_type(self._var_type(*pv), name, via)
                return Lookup(reason=UNKNOWN_RECEIVER)
            if ctx.fn is not None and b.name == ctx.fn.receiver_name and b.line == ctx.fn.line:
                via = "self"
            else:
                via = "annotation" if b.type is not None else "assigned"
            return self._on_type(self.binding_type(b, ctx), name, via)
        return self._on_type(self.type_of(base, ctx, depth + 1), name, "assigned")

    def _lookup_package(self, imp: _Import, name: str) -> Lookup:
        if imp.pkg is None:
            if imp.internal:
                return Lookup(reason=MISSING_PACKAGE)
            return Lookup(via="import", external=imp.path)
        if name in imp.pkg.funcs:
            return Lookup(imp.pkg.funcs[name], "import")
        if name in imp.pkg.types:
            return Lookup(reason=CONVERSION, type=self._named(imp.pkg.types[name], 0))
        if name in imp.pkg.vars:
            t = self.underlying(self._var_type(*imp.pkg.vars[name][0]))
            return Lookup(reason=FUNC_VALUE, type=t if isinstance(t, FuncT) else None)
        return Lookup(reason=UNKNOWN_NAME)

    def _on_type(self, t: RType | None, name: str, via: str) -> Lookup:
        if t is None:
            return Lookup(reason=UNKNOWN_RECEIVER)
        if isinstance(t, External):
            return Lookup(via=EXTERNAL_CHAIN if t.chain else via, external=t.name)
        if isinstance(t, StructT):
            ft = self.underlying(self._struct_field(t, name))
            if ft is not None:
                return Lookup(reason=FUNC_VALUE, type=ft if isinstance(ft, FuncT) else None)
            return Lookup(reason=UNKNOWN_METHOD)
        if not isinstance(t, Named):
            return Lookup(reason=UNKNOWN_RECEIVER)
        methods, has_external = self.methods(t.info, name)
        if methods:
            return Lookup(methods, via)
        ft = self.underlying(self._field(t.info, name))
        if ft is not None:
            return Lookup(reason=FUNC_VALUE, type=ft if isinstance(ft, FuncT) else None)
        if has_external:
            return Lookup(via="inherited_external",
                          external=self.external_embeds(t.info)[0] if self.external_embeds(
                              t.info) else t.info.name)
        return Lookup(reason=UNKNOWN_METHOD)

    def resolve(self, call_scope: GoFunc | None, f: GoFile, line: int, callee: Expr,
                col: int = 0) -> Resolution:
        look = self.lookup(callee, _Ctx(f, call_scope, line, col))
        if look.targets:
            targets = narrow_variants(f, look.targets)
            ids = sorted({node_id(tf.rel_path, tfn.qualname) for tf, tfn in targets})
            if len(ids) == 1:
                return Resolution(RESOLVED, look.via, ids[0], ids)
            return Resolution(RESOLVED, VIA_BUILD_VARIANT, ids[0], ids)
        if look.external:
            return Resolution(EXTERNAL, look.via, external_root=look.external)
        return Resolution(UNRESOLVED, look.via, reason=look.reason or UNKNOWN_NAME)

    def resolve_reference(self, scope: GoFunc | None, f: GoFile, line: int, col: int,
                          e: Expr) -> list[str]:
        """Hàm hoặc method trong repo mà biểu thức ở vị trí giá trị trỏ tới (`f`, `pkg.F`,
        `s.handle`). Field, biến và tên không phải hàm thì trả rỗng."""
        ctx = _Ctx(f, scope, line, col)
        targets: list[tuple[GoFile, GoFunc]] = []
        if e.kind == E_NAME:
            if self._local(ctx, e.name) is None:
                targets = self._pkg_func(f, e.name)
        elif e.kind == E_SELECT and e.base is not None:
            base = e.base
            if base.kind == E_NAME and self._is_package_name(base.name, ctx):
                imp = self.imports(f)[base.name]
                if imp.pkg is not None:
                    targets = imp.pkg.funcs.get(e.name, [])
            else:
                info = None
                if base.kind == E_NAME and self._local(ctx, base.name) is None \
                        and self._pkg_var(f, base.name) is None:
                    info = self._pkg_type(f, base.name)  # method expression `T.M`
                if info is None:
                    t = self.type_of(base, ctx)
                    info = t.info if isinstance(t, Named) else None
                if info is not None and self._field(info, e.name) is None:
                    targets, _ = self.methods(info, e.name)
        targets = narrow_variants(f, targets)
        return sorted({node_id(tf.rel_path, tfn.qualname) for tf, tfn in targets})

    def method_set(self, info: TypeInfo) -> tuple[dict[str, list[tuple[GoFile, GoFunc]]],
                                                   bool]:
        """Method của một kiểu không phải interface, kể cả method được đẩy lên từ field nhúng
        (bản ở độ sâu nhỏ nhất). Cờ thứ hai: có field nhúng ngoài repo, nên method set có thể
        còn method không thấy được."""
        out: dict[str, list[tuple[GoFile, GoFunc]]] = {}
        seen: set[int] = set()
        level = [info]
        partial = False
        for _ in range(_MAX_DEPTH):
            found: dict[str, list[tuple[GoFile, GoFunc]]] = {}
            nxt: list[TypeInfo] = []
            for ti in level:
                if id(ti) in seen:
                    continue
                seen.add(id(ti))
                for name, ms in ti.methods.items():
                    found.setdefault(name, []).extend(ms)
                for f, decl in ti.decls:
                    for m in decl.methods:
                        found.setdefault(m.name, []).append((f, m))
                nxt += self.embedded(ti)
                partial = partial or bool(self.external_embeds(ti))
            for name, ms in found.items():
                out.setdefault(name, ms)
            if not nxt:
                break
            level = nxt
        return out, partial

    def interface_methods(self, info: TypeInfo) -> dict[str, list[tuple[GoFile, GoFunc]]] | None:
        """Method mà interface yêu cầu (kể cả từ interface nhúng). None nếu interface nhúng một
        interface ngoài repo không có trong `KNOWN_INTERFACES`, hoặc không có method nào."""
        out: dict[str, list[tuple[GoFile, GoFunc]]] = {}
        seen: set[int] = set()
        todo = [info]
        while todo:
            ti = todo.pop()
            if id(ti) in seen:
                continue
            seen.add(id(ti))
            for f, decl in ti.decls:
                if decl.kind != "interface":
                    return None
                for m in decl.methods:
                    out.setdefault(m.name, []).append((f, m))
                for e in decl.embeds:
                    t = self.resolve_type(e, f, None)
                    if isinstance(t, Named):
                        todo.append(t.info)
                    elif isinstance(t, External) and t.name in KNOWN_INTERFACES:
                        for name in KNOWN_INTERFACES[t.name]:
                            out.setdefault(name, [])
                    else:
                        return None
        return out or None

    def implementations(self) -> list[tuple[str, str]]:
        """Cạnh (method cài đặt, method của interface) cho mọi kiểu trong repo thoả mãn một
        interface trong repo (G5). Thoả mãn: có đủ tên method mà interface yêu cầu, cùng số
        tham số và số kết quả. Không so kiểu tham số. Kiểu có field nhúng ngoài repo chỉ được
        tính khi mọi method yêu cầu đều thấy được."""
        interfaces: list[tuple[TypeInfo, dict[str, list[tuple[GoFile, GoFunc]]]]] = []
        concrete: list[TypeInfo] = []
        for pkg in self.packages.values():
            for info in pkg.types.values():
                kind = info.kind
                if kind == "interface":
                    required = self.interface_methods(info)
                    if required:
                        interfaces.append((info, required))
                elif kind in ("struct", "other"):
                    concrete.append(info)
        by_name: dict[str, list[tuple[TypeInfo, dict[str, list[tuple[GoFile, GoFunc]]]]]] = {}
        for info in concrete:
            ms, _ = self.method_set(info)
            for name in ms:
                by_name.setdefault(name, []).append((info, ms))
        out: set[tuple[str, str]] = set()
        for _, required in interfaces:
            rarest = min(required, key=lambda n: len(by_name.get(n, [])))
            for _, ms in by_name.get(rarest, []):
                if not all(name in ms and _same_shape(ms[name][0][1], decls)
                           for name, decls in required.items()):
                    continue
                for name, decls in required.items():
                    for impl_file, impl in ms[name]:
                        if impl.abstract:
                            continue
                        for iface_file, iface_m in decls:
                            out.add((node_id(impl_file.rel_path, impl.qualname),
                                     node_id(iface_file.rel_path, iface_m.qualname)))
        return sorted(out)

    # --- cạnh khác ----------------------------------------------------------------------------

    def type_ref_files(self, f: GoFile) -> set[str]:
        """File định nghĩa các kiểu `pkg.T` mà file nhắc tới (cho cạnh IMPORTS, G7)."""
        out: set[str] = set()
        imports = self.imports(f)
        for ref in f.type_refs:
            imp = imports.get(ref.pkg or "")
            if imp is None or imp.pkg is None:
                continue
            info = imp.pkg.types.get(ref.name)
            if info is not None:
                out.update(tf.rel_path for tf, _ in info.decls)
        return out

    def is_suite(self, info: TypeInfo) -> bool:
        """Struct nhúng `suite.Suite` của testify (trực tiếp hoặc qua struct khác)."""
        seen: set[int] = set()
        todo = [info]
        while todo:
            ti = todo.pop()
            if id(ti) in seen:
                continue
            seen.add(id(ti))
            if any(n.endswith("stretchr/testify/suite.Suite") for n in self.external_embeds(ti)):
                return True
            todo += self.embedded(ti)
        return False


def file_goos(rel_path: str) -> str | None:
    """GOOS trong hậu tố tên file theo quy ước của `go build`, None nếu không có."""
    stem = rel_path.rsplit("/", 1)[-1].removesuffix(".go").removesuffix("_test")
    parts = stem.split("_")[1:]
    for part in parts[-2:]:
        if part in GOOS:
            return part
    return None


# Tag `unix` của `go build` đúng với các hệ điều hành này.
_UNIX = frozenset({"aix", "android", "darwin", "dragonfly", "freebsd", "hurd", "illumos", "ios",
                   "linux", "netbsd", "openbsd", "solaris"})
_BUILD_TOKEN = re.compile(r"\s*(\|\||&&|!|\(|\)|[\w.]+)")


def build_allows(expr: str, goos: str) -> bool | None:
    """Biểu thức `//go:build` có thể đúng khi GOOS là `goos` không. Logic ba giá trị: tag
    GOOS và `unix` biết đúng/sai, `ignore` luôn sai, tag khác (GOARCH, `cgo`, tag tự đặt) là
    không biết (None). Biểu thức rỗng hoặc không đọc được trả None."""
    tokens = _BUILD_TOKEN.findall(expr)
    if not expr.strip() or "".join(tokens) != re.sub(r"\s", "", expr):
        return None
    pos = 0

    def atom() -> bool | None:
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError
        tok = tokens[pos]
        pos += 1
        if tok == "!":
            v = atom()
            return None if v is None else not v
        if tok == "(":
            v = disj()
            if pos >= len(tokens) or tokens[pos] != ")":
                raise ValueError
            pos += 1
            return v
        if tok in GOOS:
            return tok == goos
        if tok == "unix":
            return goos in _UNIX
        if tok == "ignore":
            return False
        if tok in ("&&", "||", ")"):
            raise ValueError
        return None

    def conj() -> bool | None:
        nonlocal pos
        v = atom()
        while pos < len(tokens) and tokens[pos] == "&&":
            pos += 1
            w = atom()
            v = False if v is False or w is False else (None if v is None or w is None else True)
        return v

    def disj() -> bool | None:
        nonlocal pos
        v = conj()
        while pos < len(tokens) and tokens[pos] == "||":
            pos += 1
            w = conj()
            v = True if v is True or w is True else (None if v is None or w is None else False)
        return v

    try:
        out = disj()
    except ValueError:
        return None
    return out if pos == len(tokens) else None


def file_os(f: GoFile) -> str | None:
    """Hệ điều hành mà file chắc chắn được biên dịch cho: hậu tố tên file, hoặc `//go:build`
    chỉ có thể đúng với đúng một GOOS. None nếu không biết."""
    goos = file_goos(f.rel_path)
    if goos is not None or not f.build:
        return goos
    possible = [g for g in sorted(GOOS) if build_allows(f.build, g) is not False]
    return possible[0] if len(possible) == 1 else None


def narrow_variants(caller: GoFile, targets: list[tuple[GoFile, GoFunc]]
                    ) -> list[tuple[GoFile, GoFunc]]:
    """Nhiều bản của cùng một tên (G4): biết hệ điều hành của file gọi thì bỏ các bản mà hậu
    tố tên file hoặc `//go:build` loại trừ hệ điều hành đó, nếu còn ít nhất một bản."""
    if len(targets) < 2:
        return targets
    goos = file_os(caller)
    if goos is None:
        return targets
    kept = [t for t in targets if file_goos(t[0].rel_path) in (goos, None)
            and build_allows(t[0].build, goos) is not False]
    return kept or targets


def _same_shape(impl: GoFunc, decls: list[tuple[GoFile, GoFunc]]) -> bool:
    """Cùng số tham số và số kết quả với method của interface (interface ngoài repo trong
    `KNOWN_INTERFACES` chỉ so tên)."""
    if not decls:
        return True
    want = decls[0][1]
    return len(impl.params) == len(want.params) and len(impl.results) == len(want.results)


def _element(t: RType | None) -> RType | None:
    """Phần tử (index, `range`, `<-`) của một kiểu ngoài repo: cũng là kiểu ngoài repo."""
    if isinstance(t, External) and t.name not in BUILTIN_TYPES:
        return External(f"{t.name}[]", chain=True)
    return None


def _pack(results: tuple[RType | None, ...]) -> RType | None:
    if not results:
        return None
    return results[0] if len(results) == 1 else Multi(results)


__all__ = ["GoResolver", "Lookup", "TypeInfo", "default_aliases", "is_test_func", "node_id"]
