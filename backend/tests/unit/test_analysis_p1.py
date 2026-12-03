"""Lỗi P1 của đợt kiểm toán bộ phân tích: các ca tạo cạnh sai (không chỉ mất cạnh).

Mỗi test là một ca tái hiện nhỏ; trước khi sửa, cạnh trong `assert ... not in` có mặt.
"""

from pathlib import Path

from explorer.analysis import CALLS, IMPORTS, USES_FIXTURE, analyze
from explorer.analysis.graph import OVERRIDES


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def test_python_local_import_does_not_shadow_file_import(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.py": ("from b import helper\n"
                 "def f():\n    from c import helper\n    helper()\n"
                 "def g():\n    helper()\n"
                 "def h():\n    from c import helper\n    def inner():\n        helper()\n"),
        "b.py": "def helper():\n    pass\n",
        "c.py": "def helper():\n    pass\n"})
    calls = _edges(root, CALLS)
    assert ("a.py::f", "c.py::helper") in calls
    assert ("a.py::g", "b.py::helper") in calls
    assert ("a.py::g", "c.py::helper") not in calls
    assert ("a.py::h.inner", "c.py::helper") in calls  # hàm lồng thấy import của hàm cha
    assert {("a.py", "b.py"), ("a.py", "c.py")} <= _edges(root, IMPORTS)


def test_java_private_method_does_not_override(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Top.java": "package p;\npublic class Top { void h() {} }\n",
        "p/Base.java": "package p;\npublic class Base extends Top { private void h() {} }\n",
        "p/Sub.java": "package p;\npublic class Sub extends Base {\n  private void q() {}\n"
                      "  void h() {} }\n",
        "p/Q.java": "package p;\npublic class Q extends Sub { private void q() {} }\n"})
    overrides = _edges(root, OVERRIDES)
    # Base.h private: Sub.h bỏ qua nó và ghi đè Top.h; Base.h tự nó không ghi đè gì.
    assert ("p/Sub.java::Sub.h()", "p/Top.java::Top.h()") in overrides
    assert ("p/Sub.java::Sub.h()", "p/Base.java::Base.h()") not in overrides
    assert ("p/Base.java::Base.h()", "p/Top.java::Top.h()") not in overrides
    assert ("p/Q.java::Q.q()", "p/Sub.java::Sub.q()") not in overrides


def test_java_varargs_and_array_are_same_signature(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Base.java": "package p;\npublic class Base { void log(String... a) {} }\n",
        "p/Sub.java": "package p;\npublic class Sub extends Base { void log(String[] a) {} }\n"})
    assert ("p/Sub.java::Sub.log(String[])", "p/Base.java::Base.log(String...)") in _edges(
        root, OVERRIDES)


def test_java_c_style_array_declarators(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Foo.java": "package p;\npublic class Foo { void bar() {} }\n",
        "p/C.java": ("package p;\npublic class C {\n  Foo fs[];\n"
                     "  void f(Foo x) { x.bar(); }\n  void f(Foo x[]) { x.bar(); }\n"
                     "  void g() { Foo arr[] = null; arr.bar(); fs.bar(); }\n}\n")})
    graph = analyze(root)
    ids = {n.id for n in graph.nodes}
    assert {"p/C.java::C.f(Foo)", "p/C.java::C.f(Foo[])"} <= ids
    calls = {(e.source, e.target) for e in graph.edges if e.kind == CALLS}
    assert ("p/C.java::C.f(Foo)", "p/Foo.java::Foo.bar()") in calls
    # Mảng không có method `bar`: không được nối tới Foo.bar.
    assert ("p/C.java::C.f(Foo[])", "p/Foo.java::Foo.bar()") not in calls
    assert ("p/C.java::C.g()", "p/Foo.java::Foo.bar()") not in calls


def test_ts_before_after_functions_are_not_hooks(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.test.ts": (
        "function before() { return 1; }\n"
        "function after(x: number) { return x; }\n"
        "function resetDb() {}\n"
        "function getCases() { return []; }\n"
        "before();\n"
        "beforeEach(resetDb);\n"
        "describe('d', () => {\n  it('x', () => { before(); after(1); });\n});\n"
        "it.each(getCases())('t %s', (c) => { before(); });\n")})
    graph = analyze(root)
    calls = {(e.source, e.target) for e in graph.edges if e.kind == CALLS}
    fixtures = {(e.source, e.target) for e in graph.edges if e.kind == USES_FIXTURE}
    assert ("a.test.ts::d > x", "a.test.ts::before") in calls
    assert ("a.test.ts::d > x", "a.test.ts::after") in calls
    assert ("a.test.ts::beforeEach", "a.test.ts::resetDb") in calls
    assert ("a.test.ts", "a.test.ts::getCases") in calls
    assert fixtures == {("a.test.ts::d > x", "a.test.ts::beforeEach"),
                        ("a.test.ts::t %s", "a.test.ts::beforeEach")}
