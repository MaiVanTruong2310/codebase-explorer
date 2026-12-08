"""Go (giai đoạn 1, `docs/design/go-plan.md`): parse bằng `parsing/go`, đọc `go.mod` bằng
`resolve/go_modules.py`, resolve lời gọi bằng `resolve/go_resolver.py`, rồi thêm node và cạnh
CALLS, INHERITS, IMPORTS, USES_FIXTURE.

- Type (struct, interface, `type X Y`, alias) là node CLASS `<file>::T`. Hàm là FUNCTION
  `<file>::F`; method là METHOD `<file>::T.M` theo file chứa method (G3), cha là node type nếu
  type khai báo cùng file, nếu không thì là file. Method khai báo trong interface là METHOD
  `<file>::I.M` có decorator giả `go:abstract`. `init()` lặp lại thành `init#2`...; hàm literal
  gán cho biến cấp package (`var h = func() {...}`) là FUNCTION mang tên biến.
- Lời gọi trỏ tới nhiều bản của cùng một tên (build variant, G4) thành cạnh tới mọi bản,
  mức medium.
- INHERITS: struct nhúng struct, interface nhúng interface (G6), khi kiểu được nhúng nằm trong
  repo.
- OVERRIDES (G5, giai đoạn 2): method cài đặt -> method của interface trong repo mà kiểu thoả
  mãn (so tên, số tham số, số kết quả; xem `GoResolver.implementations`). `impact` và `trace`
  đi qua cạnh này như với Java, C#, TS, nên lời gọi qua interface tới được bản cài đặt.
- REFERENCES (giai đoạn 2): hàm hoặc method dùng như giá trị ở đối số, vế phải phép gán,
  `return`, phần tử composite literal, giá trị gửi vào channel (`mux.HandleFunc("/", h.serve)`).
- File có dòng `// Code generated ... DO NOT EDIT.` (G9): mọi node trong file có decorator giả
  `go:generated`, nên dead code không báo code sinh ra.
- IMPORTS: file -> file định nghĩa hàm hoặc kiểu của package khác mà file dùng thật (G7), không
  tạo cạnh tới mọi file của package được import.
- Test (file `_test.go`): `TestXxx`, `BenchmarkXxx`, `FuzzXxx`, `ExampleXxx`, và method `TestXxx`
  của struct nhúng `suite.Suite` (testify). Mỗi bài test có cạnh USES_FIXTURE tới `TestMain`
  cùng thư mục, và bài test testify tới `SetupSuite`/`SetupTest`/`BeforeTest`/`SetupSubTest`
  của suite.
- Điểm vào (decorator giả, xem `entry_points.go_entry_decorator`): `go:main` cho `main()` của
  package `main`, `go:init` cho `init()`, `go:exported` cho hàm và method viết hoa của package
  thư viện (không phải `main`, không dưới `internal/`) vì có thể được gọi từ ngoài repo,
  `go:interface` cho method trùng tên method của interface thư viện chuẩn hay gặp (`String`,
  `Error`, `ServeHTTP`...).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..graph import (
    CALLS,
    IMPORTS,
    INHERITS,
    OVERRIDES,
    REFERENCES,
    USES_FIXTURE,
    GraphBuilder,
    Node,
)
from ..kinds import CLASS, FUNCTION, METHOD
from ..parsing.go import EXTENSIONS, GO, GoFile, new_parser, parse_file
from ..parsing.go.model import GoFunc
from ..resolve import HIGH, RESOLVED, confidence
from ..resolve.go_modules import GoModules, is_go_config
from ..resolve.go_resolver import GoResolver, TypeInfo, is_test_func, node_id
from .base import SourceText

GO_MAIN = "go:main"
GO_INIT = "go:init"
GO_EXPORTED = "go:exported"
GO_INTERFACE = "go:interface"
GO_ABSTRACT = "go:abstract"
GO_GENERATED = "go:generated"

# Method mà thư viện chuẩn gọi qua interface (fmt.Stringer, error, http.Handler, json,
# sort.Interface, heap, io, sql...): kiểu cài đặt chúng thường không có lời gọi trực tiếp.
_STD_INTERFACE_METHODS = frozenset({
    "String", "GoString", "Error", "Format", "Unwrap", "Is", "As", "ServeHTTP",
    "MarshalJSON", "UnmarshalJSON", "MarshalText", "UnmarshalText", "MarshalBinary",
    "UnmarshalBinary", "Len", "Less", "Swap", "Push", "Pop", "Read", "Write", "Close", "Seek",
    "ReadFrom", "WriteTo", "Scan", "Value", "Timeout", "Temporary"})
_SUITE_SETUP = ("SetupSuite", "SetupTest", "BeforeTest", "SetupSubTest")


def skipped_path(rel_path: str) -> bool:
    """Thư mục mà công cụ Go bỏ qua: tên bắt đầu bằng `_` hoặc `.`."""
    return any(d.startswith(("_", ".")) for d in rel_path.split("/")[:-1])


class GoLanguage:
    name = GO
    extensions = frozenset(EXTENSIONS)
    skip_dirs = frozenset({"vendor", "testdata"})

    def is_config(self, file_name: str) -> bool:
        return is_go_config(file_name)

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        go_mods: dict[str, bytes] = {}
        code: list[SourceText] = []
        for s in sources:
            if is_go_config(s.rel_path.rsplit("/", 1)[-1]):
                go_mods[s.rel_path] = s.data
            elif not skipped_path(s.rel_path):
                code.append(s)
        parser = new_parser()
        files = [parse_file(parser, s.rel_path, s.data) for s in code]
        add_go_graph(builder, files, GoModules(go_mods))


def add_go_graph(b: GraphBuilder, files: list[GoFile], modules: GoModules) -> None:
    resolver = GoResolver(files, modules)
    tests: dict[str, list[str]] = {}  # thư mục -> id bài test
    for f in files:
        _add_nodes(b, f, resolver, tests)
    for f in files:
        funcs = {fn.qualname: fn for fn in f.funcs}
        pkg_dir = resolver.package_of(f).key[0]
        imported: set[str] = set()
        for call in f.calls:
            scope = funcs.get(call.scope) if call.scope else None
            res = resolver.resolve(scope, f, call.line, call.callee, call.col)
            b.count_resolution(res)
            level = confidence(res)
            if level is None or res.kind != RESOLVED:
                continue
            source = node_id(f.rel_path, call.scope) if call.scope else f.rel_path
            for target in res.candidates:
                b.edge(source, target, CALLS, level, call.line)
                target_file = target.split("::", 1)[0]
                if target_file.rpartition("/")[0] != pkg_dir:
                    imported.add(target_file)
        for ref in f.refs:
            scope = funcs.get(ref.scope) if ref.scope else None
            source = node_id(f.rel_path, ref.scope) if ref.scope else f.rel_path
            for target in resolver.resolve_reference(scope, f, ref.line, ref.col, ref.expr):
                if target != source:
                    b.edge(source, target, REFERENCES, None, ref.line)
        imported |= resolver.type_ref_files(f)
        for target_file in sorted(imported - {f.rel_path}):
            b.edge(f.rel_path, target_file, IMPORTS)
    for pkg in resolver.packages.values():
        for info in pkg.types.values():
            parents = resolver.embedded(info)
            for tf, decl in info.decls:
                for parent in parents:
                    for target in parent.node_ids():
                        b.edge(node_id(tf.rel_path, decl.name), target, INHERITS)
    for impl, iface in resolver.implementations():
        b.edge(impl, iface, OVERRIDES)
    _add_fixtures(b, files, resolver, tests)


def _add_nodes(b: GraphBuilder, f: GoFile, resolver: GoResolver,
               tests: dict[str, list[str]]) -> None:
    b.add_file(f.rel_path, f.lines, f.has_error, GO)
    pkg = resolver.package_of(f)
    library = f.package != "main" and "internal" not in f.rel_path.split("/")[:-1]
    declared = {t.name for t in f.types}
    generated = [GO_GENERATED] if f.generated else []
    for t in f.types:
        tid = node_id(f.rel_path, t.name)
        b.add_node(Node(tid, CLASS, t.name, f.rel_path, f.rel_path, qualname=t.name,
                        line=t.line, end_line=t.end_line, decorators=list(generated)))
        for m in t.methods:
            b.add_node(Node(node_id(f.rel_path, m.qualname), METHOD, m.name, f.rel_path, tid,
                            qualname=m.qualname, line=m.line, end_line=m.end_line,
                            decorators=[GO_ABSTRACT, *generated]))
    for fn in f.funcs:
        nid = node_id(f.rel_path, fn.qualname)
        parent = f.rel_path
        if fn.receiver is not None and fn.receiver in declared:
            parent = node_id(f.rel_path, fn.receiver)
        is_test = f.is_test_file and _is_test(fn, resolver, pkg.types)
        if is_test:
            tests.setdefault(pkg.key[0], []).append(nid)
        b.add_node(Node(nid, METHOD if fn.receiver else FUNCTION, fn.name, f.rel_path, parent,
                        qualname=fn.qualname, line=fn.line, end_line=fn.end_line,
                        decorators=[*_entries(f, fn, library and not f.is_test_file),
                                    *generated],
                        is_test=is_test))


def _is_test(fn: GoFunc, resolver: GoResolver, types: dict[str, TypeInfo]) -> bool:
    """Bài test của `go test`, hoặc method `TestXxx` của suite testify."""
    if fn.receiver is None:
        return is_test_func(fn)
    info = types.get(fn.receiver)
    return (info is not None and fn.name.startswith("Test")
            and is_test_func(GoFunc(fn.name, fn.name, 0, 0)) and resolver.is_suite(info))


def _entries(f: GoFile, fn: GoFunc, library: bool) -> list[str]:
    out: list[str] = []
    if fn.receiver is None and fn.name == "main" and f.package == "main":
        out.append(GO_MAIN)
    if fn.receiver is None and fn.name == "init":
        out.append(GO_INIT)
    if fn.receiver is not None and fn.name in _STD_INTERFACE_METHODS:
        out.append(GO_INTERFACE)
    if library and fn.name[:1].isupper() and (fn.receiver is None or fn.receiver[:1].isupper()):
        out.append(GO_EXPORTED)
    return out


def _add_fixtures(b: GraphBuilder, files: list[GoFile], resolver: GoResolver,
                  tests: dict[str, list[str]]) -> None:
    """USES_FIXTURE: bài test -> `TestMain` cùng thư mục (`go test` chạy mọi bài test của thư
    mục qua `TestMain`); bài test testify -> method setup của suite."""
    for f in files:
        if not f.is_test_file:
            continue
        pkg = resolver.package_of(f)
        for fn in f.funcs:
            if fn.receiver is None and fn.name == "TestMain":
                main_id = node_id(f.rel_path, fn.qualname)
                for test in tests.get(pkg.key[0], []):
                    b.edge(test, main_id, USES_FIXTURE, HIGH)
            elif fn.receiver is not None and _is_test(fn, resolver, pkg.types):
                info = pkg.types[fn.receiver]
                test_id = node_id(f.rel_path, fn.qualname)
                for setup in _SUITE_SETUP:
                    targets, _ = resolver.methods(info, setup)
                    for tf, tfn in targets:
                        b.edge(test_id, node_id(tf.rel_path, tfn.qualname), USES_FIXTURE, HIGH)


__all__ = ["GoLanguage", "add_go_graph", "skipped_path"]
