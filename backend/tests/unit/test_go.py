"""Go giai đoạn 1: extractor, go.mod, resolver, cạnh, nhận diện test và điểm vào.

Kế hoạch và quyết định G1–G10: docs/design/go-plan.md.
"""

from pathlib import Path

from explorer.analysis import CALLS, IMPORTS, INHERITS, USES_FIXTURE, analyze
from explorer.analysis.entry_points import entry_decorator_for
from explorer.analysis.parsing.go import new_parser, parse_file
from explorer.analysis.parsing.go.model import TFunc, TName, TSlice
from explorer.analysis.resolve.go_modules import GoModules, module_path
from explorer.analysis.resolve.go_resolver import build_allows, default_aliases, file_goos

MOD = "module example.com/app\n\ngo 1.22\n"


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def _calls(root: Path) -> set[tuple[str, str]]:
    return _edges(root, CALLS)


# --- extractor ----------------------------------------------------------------------------


def test_extract_declarations() -> None:
    src = (b"package shop\n"
           b"import (\n\tf \"fmt\"\n\t. \"strings\"\n\t_ \"embed\"\n\t\"example.com/app/db\"\n)\n"
           b"type Base struct{ id int }\n"
           b"type Svc struct {\n\tBase\n\t*db.Conn\n\tname string\n\thook func() error\n}\n"
           b"type Reader interface {\n\tio\n\tRead(p []byte) (int, error)\n}\n"
           b"type List[T any] struct{ items []T }\n"
           b"func (l *List[T]) Push(v T) {}\n"
           b"func (s *Svc) Run(xs ...int) (n int, err error) { return }\n"
           b"func init() {}\nfunc init() {}\n"
           b"var handler = func() { helper() }\n")
    f = parse_file(new_parser(), "shop/a.go", src)
    assert f.package == "shop"
    assert [(i.alias, i.path) for i in f.imports] == [
        ("f", "fmt"), (".", "strings"), ("_", "embed"), (None, "example.com/app/db")]
    svc = next(t for t in f.types if t.name == "Svc")
    assert svc.kind == "struct"
    assert svc.embeds == [TName(None, "Base"), TName("db", "Conn")]
    assert ("hook", TFunc((TName(None, "error"),))) in svc.fields
    reader = next(t for t in f.types if t.name == "Reader")
    assert reader.embeds == [TName(None, "io")]
    assert [m.qualname for m in reader.methods] == ["Reader.Read"]
    quals = [fn.qualname for fn in f.funcs]
    assert quals == ["List.Push", "Svc.Run", "init", "init#2", "handler"]
    push = f.funcs[0]
    assert push.receiver == "List" and "T" in push.type_params
    run = f.funcs[1]
    assert run.params == [("xs", TSlice(TName(None, "int")))]
    assert run.results == (TName(None, "int"), TName(None, "error"))
    assert [c.scope for c in f.calls] == ["handler"]


def test_generic_call_is_kept_as_call() -> None:
    f = parse_file(new_parser(), "a.go", b"package p\nfunc f() { Map[int](xs) }\n")
    assert [c.callee.name for c in f.calls] == ["Map"]


# --- go.mod -------------------------------------------------------------------------------


def test_go_modules_longest_prefix() -> None:
    assert module_path(b"// c\nmodule \"example.com/x\" // y\n") == "example.com/x"
    mods = GoModules({"go.mod": MOD.encode(),
                      "tools/go.mod": b"module example.com/app/tools\n"})
    assert mods.dir_for("example.com/app/internal/db") == "internal/db"
    assert mods.dir_for("example.com/app") == ""
    assert mods.dir_for("example.com/app/tools/gen") == "tools/gen"
    assert mods.dir_for("github.com/other/lib") is None


def test_default_aliases() -> None:
    assert "yaml" in default_aliases("gopkg.in/yaml.v3")
    assert "redis" in default_aliases("github.com/redis/go-redis/v9")
    assert "perf" in default_aliases("github.com/hodgesds/perf-utils")


# --- resolve ------------------------------------------------------------------------------


def test_package_and_import_calls(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "main.go": ("package main\nimport (\n\t\"fmt\"\n\tstore \"example.com/app/db\"\n)\n"
                    "func main() { run(); store.Open(); fmt.Println() }\n"
                    "func run() { len(nil) }\n"),
        "db/db.go": "package db\nfunc Open() {}\n",
    })
    graph = analyze(root)
    calls = {(e.source, e.target, e.confidence) for e in graph.edges if e.kind == CALLS}
    assert ("main.go::main", "main.go::run", "high") in calls
    assert ("main.go::main", "db/db.go::Open", "high") in calls
    assert graph.stats["calls"]["external"] == 2  # fmt.Println, len
    assert ("main.go", "db/db.go") in {(e.source, e.target) for e in graph.edges
                                        if e.kind == IMPORTS}


def test_receiver_types(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "svc.go": (
            "package svc\n"
            "type Repo struct{}\nfunc (r *Repo) Save() error { return nil }\n"
            "func NewRepo() (*Repo, error) { return &Repo{}, nil }\n"
            "type Svc struct{ repo *Repo; repos map[string]*Repo }\n"
            "func (s *Svc) Do(p *Repo, xs []Repo) {\n"
            "\ts.repo.Save()\n"          # field
            "\tp.Save()\n"               # tham số
            "\tr, err := NewRepo()\n"    # nhiều giá trị trả về
            "\t_ = err\n\tr.Save()\n"
            "\tfor _, x := range xs { x.Save() }\n"
            "\tfor _, y := range s.repos { y.Save() }\n"
            "\tvar z Repo\n\tz.Save()\n"
            "\t(&Repo{}).Save()\n"
            "\tnew(Repo).Save()\n"
            "}\n"),
    })
    graph = analyze(root)
    lines = next(e.lines for e in graph.edges
                 if (e.source, e.target) == ("svc.go::Svc.Do", "svc.go::Repo.Save"))
    assert lines == [7, 8, 11, 12, 13, 15, 16, 17]
    assert graph.stats["calls_by_reason"] == {}


def test_shadowed_name_in_declaration(tmp_path: Path) -> None:
    """Vế phải của `user, err := user.Current()` vẫn thấy package `user`."""
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport \"example.com/app/user\"\n"
                 "func f() { if user, err := user.Current(); err == nil { user.Name() } }\n"),
        "user/u.go": ("package user\ntype U struct{}\nfunc (U) Name() string { return \"\" }\n"
                      "func Current() (U, error) { return U{}, nil }\n"),
    })
    assert {("a.go::f", "user/u.go::Current"), ("a.go::f", "user/u.go::U.Name")} <= _calls(root)


def test_embedding_and_interfaces(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\n"
                 "type Base struct{}\nfunc (b *Base) ID() int { return 0 }\n"
                 "type Engine struct{ *Base }\n"
                 "type Runner interface{ Run() }\n"
                 "type Both interface{ Runner }\n"
                 "func use(e *Engine, r Both) { e.ID(); r.Run() }\n"),
    })
    calls = _calls(root)
    assert ("a.go::use", "a.go::Base.ID") in calls
    assert ("a.go::use", "a.go::Runner.Run") in calls
    assert _edges(root, INHERITS) == {("a.go::Engine", "a.go::Base"),
                                      ("a.go::Both", "a.go::Runner")}


def test_build_variants(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": "package a\nfunc f() { cpu() }\n",
        "cpu_linux.go": "//go:build linux\npackage a\nfunc cpu() {}\n",
        "cpu_darwin.go": "//go:build darwin\npackage a\nfunc cpu() {}\n",
    })
    graph = analyze(root)
    calls = {(e.target, e.confidence) for e in graph.edges if e.kind == CALLS}
    assert calls == {("cpu_linux.go::cpu", "medium"), ("cpu_darwin.go::cpu", "medium")}
    assert graph.stats["calls_by_via"]["build_variant"] == 1


def test_external_chain_and_no_guess(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport \"net/http/httptest\"\n"
                 "type T struct{}\nfunc (T) Close() {}\n"
                 "func f(x interface{ Len() int }, g func()) {\n"
                 "\tw := httptest.NewRecorder()\n\tw.Body.String()\n"
                 "\tg()\n\tT(T{}).Close()\n}\n"),
    })
    graph = analyze(root)
    assert graph.stats["calls_by_via"]["external_chain"] == 1
    assert graph.stats["calls_by_reason"]["func_value"] == 1
    assert graph.stats["calls_by_reason"]["conversion"] == 1
    assert ("a.go::f", "a.go::T.Close") in _calls(root)


def test_method_on_type_declared_in_other_file(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "t.go": "package a\ntype T struct{}\n",
        "m.go": "package a\nfunc (t T) M() {}\n",
    })
    graph = analyze(root)
    node = next(n for n in graph.nodes if n.id == "m.go::T.M")
    assert node.parent == "m.go"
    assert next(n for n in graph.nodes if n.id == "t.go::T").kind == "class"


def test_test_package_sees_package_by_import(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "lib/lib.go": "package lib\nfunc Do() {}\n",
        "lib/lib_test.go": ("package lib_test\nimport (\n\t\"testing\"\n"
                            "\t\"example.com/app/lib\"\n)\n"
                            "func TestDo(t *testing.T) { lib.Do() }\n"
                            "func TestMain(m *testing.M) { m.Run() }\n"
                            "func helper() {}\n"),
    })
    graph = analyze(root)
    tests = {n.id for n in graph.nodes if n.is_test}
    assert tests == {"lib/lib_test.go::TestDo"}
    assert ("lib/lib_test.go::TestDo", "lib/lib.go::Do") in _calls(root)
    assert _edges(root, USES_FIXTURE) == {("lib/lib_test.go::TestDo",
                                           "lib/lib_test.go::TestMain")}


def test_testify_suite(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "s_test.go": ("package a\nimport \"github.com/stretchr/testify/suite\"\n"
                      "type S struct{ suite.Suite }\n"
                      "func (s *S) SetupTest() {}\n"
                      "func (s *S) TestA() { s.Equal(1, 1) }\n"
                      "func (s *S) helper() {}\n"),
    })
    graph = analyze(root)
    assert {n.id for n in graph.nodes if n.is_test} == {"s_test.go::S.TestA"}
    assert _edges(root, USES_FIXTURE) == {("s_test.go::S.TestA", "s_test.go::S.SetupTest")}
    assert graph.stats["calls_by_via"]["inherited_external"] == 1


def test_entry_points_and_skipped_dirs(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "cmd/main.go": "package main\nfunc main() {}\nfunc init() {}\nfunc Exported() {}\n",
        "lib/lib.go": ("package lib\nfunc Public() {}\nfunc private() {}\n"
                       "type E struct{}\nfunc (E) Error() string { return \"\" }\n"
                       "type I interface{ M() }\n"),
        "internal/x/x.go": "package x\nfunc Hidden() {}\n",
        "vendor/v/v.go": "package v\nfunc V() {}\n",
        "testdata/t.go": "package t\nfunc T() {}\n",
        "_tools/t.go": "package t\nfunc T() {}\n",
    })
    graph = analyze(root)
    deco = {n.id: entry_decorator_for(n.path, n.decorators, n.name) for n in graph.nodes
            if n.kind in ("function", "method")}
    assert deco == {
        "cmd/main.go::main": "go:main", "cmd/main.go::init": "go:init",
        "cmd/main.go::Exported": None, "lib/lib.go::Public": "go:exported",
        "lib/lib.go::private": None, "lib/lib.go::E.Error": "go:interface",
        "lib/lib.go::I.M": "go:abstract", "internal/x/x.go::Hidden": None,
    }
    assert graph.stats["files_by_language"] == {"go": 3}


# --- giai đoạn 2 --------------------------------------------------------------------------


def test_interface_implementations(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport \"io\"\n"
                 "type Runner interface{ Run(n int); Stop() error }\n"
                 "type Full struct{}\nfunc (Full) Run(n int) {}\nfunc (*Full) Stop() error "
                 "{ return nil }\n"
                 "type Half struct{}\nfunc (Half) Run(n int) {}\n"
                 "type Wrong struct{}\nfunc (Wrong) Run() {}\nfunc (Wrong) Stop() error "
                 "{ return nil }\n"
                 "type Wrapped struct{ Full }\n"
                 "type Err interface{ error; Code() int }\n"
                 "type E struct{}\nfunc (E) Error() string { return \"\" }\n"
                 "func (E) Code() int { return 0 }\n"
                 "type Seek interface{ io.Seeker; Name() string }\n"
                 "type S struct{}\nfunc (S) Name() string { return \"\" }\n"),
    })
    assert _edges(root, "OVERRIDES") == {
        ("a.go::Full.Run", "a.go::Runner.Run"), ("a.go::Full.Stop", "a.go::Runner.Stop"),
        ("a.go::E.Code", "a.go::Err.Code"),
    }


def test_references_to_functions(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport \"net/http\"\n"
                 "type H struct{}\nfunc (h *H) serve(w http.ResponseWriter, r *http.Request) {}\n"
                 "func helper() {}\nfunc other() {}\n"
                 "var hook = helper\n"
                 "func setup(h *H, run func(func())) {\n"
                 "\thttp.HandleFunc(\"/\", h.serve)\n"
                 "\trun(other)\n"
                 "\tm := map[string]func(){\"a\": helper}\n\t_ = m\n"
                 "\tx := 1\n\trun(func() { _ = x })\n}\n"),
    })
    assert _edges(root, "REFERENCES") == {
        ("a.go", "a.go::helper"), ("a.go::setup", "a.go::H.serve"),
        ("a.go::setup", "a.go::other"), ("a.go::setup", "a.go::helper"),
    }


def test_library_generic_results(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport (\n\t\"slices\"\n\t\"sync\"\n)\n"
                 "type E struct{}\nfunc (E) Run() {}\n"
                 "var engine = sync.OnceValue(func() *E { return &E{} })\n"
                 "func f(xs []E) {\n\tengine().Run()\n\tys := slices.Clone(xs)\n"
                 "\tys[0].Run()\n\tslices.Max(xs).Run()\n}\n"),
    })
    edge = next(e for e in analyze(root).edges
                if (e.source, e.target) == ("a.go::f", "a.go::E.Run"))
    assert edge.lines == [10, 12, 13]


def test_generated_files_are_entries(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "cmd/gen.go": ("// Code generated by stringer; DO NOT EDIT.\n\npackage main\n"
                       "func unused() {}\n"),
        "cmd/main.go": "package main\n// Code generated by x; DO NOT EDIT.\nfunc f() {}\n",
    })
    deco = {n.id: entry_decorator_for(n.path, n.decorators, n.name)
            for n in analyze(root).nodes if n.kind == "function"}
    assert deco == {"cmd/gen.go::unused": "go:generated", "cmd/main.go::f": None}


def test_os_variants_follow_caller_suffix(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "use_linux.go": "package a\nfunc f() { cpu() }\n",
        "use.go": "package a\nfunc g() { cpu() }\n",
        "cpu_linux.go": "package a\nfunc cpu() {}\n",
        "cpu_darwin.go": "package a\nfunc cpu() {}\n",
    })
    assert _calls(root) == {("use_linux.go::f", "cpu_linux.go::cpu"),
                            ("use.go::g", "cpu_linux.go::cpu"),
                            ("use.go::g", "cpu_darwin.go::cpu")}
    assert file_goos("a/x_linux_amd64.go") == "linux"
    assert file_goos("a/x_windows_test.go") == "windows"
    assert file_goos("a/linux.go") is None


# --- sửa lỗi tìm thấy khi chấm tập kiểm tra lần 1 ----------------------------------------


def test_generic_function_instantiation(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "set/set.go": ("package set\ntype Set[T comparable] struct{}\n"
                       "func New[T comparable]() *Set[T] { return nil }\n"
                       "func (s *Set[T]) Add(v T) {}\n"),
        "a.go": ("package a\nimport \"example.com/app/set\"\n"
                 "func Pair[K, V any]() {}\n"
                 "func f(hs []func()) {\n"
                 "\tPair[int, string]()\n\ts := set.New[string]()\n\ts.Add(\"x\")\n"
                 "\ths[0]()\n}\n"),
    })
    graph = analyze(root)
    assert {("a.go::f", "a.go::Pair"), ("a.go::f", "set/set.go::New"),
            ("a.go::f", "set/set.go::Set.Add")} <= _calls(root)
    assert graph.stats["calls_by_reason"]["func_value"] == 1


def test_build_constraint_variants(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "fs_linux.go": "package a\nfunc Fs() {}\n",
        "fs_other.go": "//go:build !linux\n\npackage a\nfunc Fs() {}\n",
        "use_linux_test.go": "package a\nfunc helper() { Fs() }\n",
        "use_unix.go": "//go:build linux && amd64\n\npackage a\nfunc g() { Fs() }\n",
        "use.go": "package a\nfunc h() { Fs() }\n",
    })
    calls = _calls(root)
    assert ("use_linux_test.go::helper", "fs_other.go::Fs") not in calls
    assert ("use_linux_test.go::helper", "fs_linux.go::Fs") in calls
    assert ("use_unix.go::g", "fs_other.go::Fs") not in calls
    assert {("use.go::h", "fs_linux.go::Fs"), ("use.go::h", "fs_other.go::Fs")} <= calls
    assert build_allows("!linux", "linux") is False
    assert build_allows("linux || darwin", "darwin") is True
    assert build_allows("unix && !cgo", "windows") is False
    assert build_allows("unix && !cgo", "linux") is None
    assert build_allows("(linux", "linux") is None


def test_member_of_external_embed_is_external(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "go.mod": MOD,
        "a.go": ("package a\nimport \"net/http/httptest\"\n"
                 "type Hub struct {\n\t*httptest.Server\n\tname string\n}\n"
                 "func (h *Hub) Name() string { return h.name }\n"
                 "func f(h *Hub) {\n\th.Config.Close()\n\th.Name()\n}\n"),
    })
    graph = analyze(root)
    assert "unknown_receiver" not in graph.stats["calls_by_reason"]
    assert graph.stats["calls_by_via"]["external_chain"] == 1
    assert ("a.go::f", "a.go::Hub.Name") in _calls(root)
