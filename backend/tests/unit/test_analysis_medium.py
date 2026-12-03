"""Lỗi mức Medium của đợt kiểm toán bộ phân tích. Mỗi test là một ca tái hiện nhỏ; trước khi
sửa, cạnh được kiểm tra thiếu hoặc sai."""

from pathlib import Path

from explorer.analysis import (
    CALLS,
    IMPORTS,
    INHERITS,
    OVERRIDES,
    REFERENCES,
    USES_FIXTURE,
    analyze,
)
from explorer.analysis.discover.code_reader import slice_lines, source_lines


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


# --- Python -------------------------------------------------------------------------------


def test_python_annotation_used_when_value_type_unknown(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.py": ("class Repo:\n    def run(self):\n        pass\n"
                 "def f():\n    repo: Repo = get_repo()\n    repo.run()\n"),
        "b.py": "class Other:\n    def run(self):\n        pass\n"})
    calls = _edges(root, CALLS)
    assert ("a.py::f", "a.py::Repo.run") in calls
    assert ("a.py::f", "b.py::Other.run") not in calls


def test_python_kwargs_comprehension_and_lambda_names_are_local(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "def helper():\n    pass\n"
        "def fn():\n    pass\n"
        "def f(**helper):\n    helper()\n"
        "def g(cbs):\n    [fn() for fn in cbs]\n"
        "def h():\n    k = lambda fn: fn()\n    return k\n")})
    calls = _edges(root, CALLS)
    assert ("a.py::f", "a.py::helper") not in calls
    assert ("a.py::g", "a.py::fn") not in calls
    assert ("a.py::h", "a.py::fn") not in calls


def test_python_test_named_function_outside_test_file_uses_no_fixture(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "conftest.py": "import pytest\n@pytest.fixture\ndef db():\n    return 1\n",
        "app/svc.py": "def test_connection(db):\n    return db\n",
        "tests/test_svc.py": "def test_ok(db):\n    assert db\n",
        # File test tên khác, chạy bằng `pytest tests/perf/micro.py` (như py4j).
        "tests/perf/micro.py": "def test_speed(db):\n    assert db\n"})
    fixtures = _edges(root, USES_FIXTURE)
    assert ("app/svc.py::test_connection", "conftest.py::db") not in fixtures
    assert ("tests/test_svc.py::test_ok", "conftest.py::db") in fixtures
    assert ("tests/perf/micro.py::test_speed", "conftest.py::db") in fixtures


def test_python_class_attribute_chain(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "class Inner:\n    def run(self):\n        pass\n"
        "class Outer:\n    inner = Inner()\n"
        "def f():\n    Outer.inner.run()\n")})
    assert ("a.py::f", "a.py::Inner.run") in _edges(root, CALLS)


# --- Java ---------------------------------------------------------------------------------


def test_java_comment_inside_extends_clause(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Base.java": "package p;\npublic class Base { void m() {} }\n",
        "p/I.java": "package p;\npublic interface I { }\n",
        "p/Sub.java": ("package p;\npublic class Sub extends /* note */ Base\n"
                       "    implements /* x */ I {\n  void m() {} }\n")})
    graph = analyze(root)
    edges = {(e.kind, e.source, e.target) for e in graph.edges}
    assert (INHERITS, "p/Sub.java::Sub", "p/Base.java::Base") in edges
    assert (INHERITS, "p/Sub.java::Sub", "p/I.java::I") in edges
    assert (OVERRIDES, "p/Sub.java::Sub.m()", "p/Base.java::Base.m()") in edges


def test_java_static_block_locals_and_record_accessor(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Foo.java": "package p;\npublic class Foo { void bar() {} }\n",
        "p/Pet.java": "package p;\npublic class Pet { String getName() { return \"\"; } }\n",
        "p/Owner.java": "package p;\npublic record Owner(Pet pet) {}\n",
        "p/C.java": ("package p;\npublic class C {\n  static {\n    Foo f = new Foo();\n"
                     "    f.bar();\n  }\n  void g(Owner o) { o.pet().getName(); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/C.java::C", "p/Foo.java::Foo.bar()") in calls
    assert ("p/C.java::C.g(Owner)", "p/Pet.java::Pet.getName()") in calls


def test_java_static_star_import_edge(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Util.java": "package p;\npublic class Util { static void u() {} }\n",
        "q/C.java": "package q;\nimport static p.Util.*;\npublic class C { void f() { u(); } }\n"})
    assert ("q/C.java", "p/Util.java") in _edges(root, IMPORTS)


# --- TypeScript ---------------------------------------------------------------------------


def test_ts_global_augmentation_is_not_self_inheritance(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": "export interface Request extends Request { x: number }\n"})
    assert _edges(root, INHERITS) == set()


def test_ts_implementer_through_sub_interface(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "interface A { run(): void }\ninterface B extends A {}\n"
        "class C implements B { run() {} }\n"
        "function f(a: A) { a.run(); }\n")})
    assert ("a.ts::f", "a.ts::C.run") in _edges(root, CALLS)


def test_ts_default_export_of_memo_is_a_function(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.tsx": ("import { memo } from 'react';\n"
                  "export default memo(function Card() { helper(); return null; });\n"
                  "function helper() {}\n"),
        "b.tsx": "import Card from './a';\nexport function App() { return <Card />; }\n"})
    calls = _edges(root, CALLS)
    assert ("a.tsx::Card", "a.tsx::helper") in calls
    assert ("b.tsx::App", "a.tsx::Card") in calls


def test_ts_tsconfig_extends_array_merges_all(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "tsconfig.base.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@a/*": ["a/*"]}}}',
        "tsconfig.other.json": '{"compilerOptions": {"strict": true}}',
        "tsconfig.json": '{"extends": ["./tsconfig.base.json", "./tsconfig.other.json"]}',
        "a/x.ts": "export function x() {}\n",
        "b.ts": "import { x } from '@a/x';\nexport function f() { x(); }\n"})
    assert ("b.ts::f", "a/x.ts::x") in _edges(root, CALLS)


def test_ts_function_in_route_table_is_referenced(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "function handleUsers() {}\nfunction list() {}\n"
        "export const routes = { '/users': handleUsers, list };\n")})
    refs = _edges(root, REFERENCES)
    assert ("a.ts", "a.ts::handleUsers") in refs
    assert ("a.ts", "a.ts::list") in refs


# --- dùng chung ---------------------------------------------------------------------------


def test_source_lines_split_like_tree_sitter() -> None:
    data = "a = ' '\nb = '\f'\r\nc\n".encode()
    assert source_lines(data) == ["a = ' '", "b = '\f'", "c"]
    assert slice_lines(data, "x.py", 3, 3).text == "c"
