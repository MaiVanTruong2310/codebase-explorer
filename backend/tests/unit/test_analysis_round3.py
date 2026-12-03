"""Kiểm toán vòng 3 của bộ phân tích: các lỗi còn lại sau commit 1112ac0 (barrel TS, chọn
overload Java, cài đặt interface qua lớp con, property Python...). Mỗi test là một ca tái hiện
nhỏ; trước khi sửa, cạnh được kiểm tra thiếu hoặc sai."""

from pathlib import Path

from explorer.analysis import CALLS, REFERENCES, analyze


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


# --- TypeScript ---------------------------------------------------------------------------


def test_ts_export_star_through_external_does_not_block_siblings(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.ts": "export * from 'npm-pkg';\nexport function fa() {}\n",
        "b.ts": "export function fb() {}\n",
        "index.ts": "export * from './a';\nexport * from './b';\n",
        "main.ts": ("import { fa, fb } from './index';\n"
                    "function g() { fb(); }\nfunction h() { fa(); }\n")})
    calls = _edges(root, CALLS)
    assert ("main.ts::g", "b.ts::fb") in calls
    assert ("main.ts::h", "a.ts::fa") in calls


def test_ts_type_only_reexport_does_not_hide_value(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "types.ts": "export type Foo = { x: number };\n",
        "impl.ts": "export function Foo() {}\nexport function Bar() {}\n",
        "index.ts": ("export type { Foo } from './types';\nexport { Foo } from './impl';\n"
                     "export interface Bar { y: number }\nexport { Bar as Baz } from './impl';\n"
                     "export { type Bar as Qux } from './types';\n"),
        "main.ts": "import { Foo } from './index';\nfunction g() { Foo(); }\n"})
    assert ("main.ts::g", "impl.ts::Foo") in _edges(root, CALLS)


def test_ts_reexported_type_only_import_resolves_receiver(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.ts": "export class Repo { save() {} }\n",
        "i.ts": "import type { Repo } from './a';\nexport type { Repo };\n",
        "m.ts": "import type { Repo } from './i';\nfunction g(r: Repo) { r.save(); }\n"})
    assert ("m.ts::g", "a.ts::Repo.save") in _edges(root, CALLS)


def test_ts_interface_call_reaches_subclass_of_abstract_implementer(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "interface Repo { save(): void; }\n"
        "abstract class BaseRepo implements Repo { abstract save(): void; }\n"
        "class PgRepo extends BaseRepo { save() {} }\n"
        "function use(r: Repo) { r.save(); }\n")})
    assert ("a.ts::use", "a.ts::PgRepo.save") in _edges(root, CALLS)


# --- Java ---------------------------------------------------------------------------------


def test_java_overload_string_does_not_match_number(tmp_path: Path) -> None:
    root = _write(tmp_path, {"p/C.java": (
        "package p;\npublic class C {\n  void f(Number n) {}\n  void f(String s) {}\n"
        "  void k(CharSequence c) {}\n  void k(Integer i) {}\n"
        "  void g() { f(\"x\"); k(1); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/C.java::C.g()", "p/C.java::C.f(String)") in calls
    assert ("p/C.java::C.g()", "p/C.java::C.f(Number)") not in calls
    assert ("p/C.java::C.g()", "p/C.java::C.k(Integer)") in calls
    assert ("p/C.java::C.g()", "p/C.java::C.k(CharSequence)") not in calls


def test_java_fixed_arity_preferred_over_varargs(tmp_path: Path) -> None:
    root = _write(tmp_path, {"p/C.java": (
        "package p;\npublic class C {\n  void f(String a) {}\n  void f(String... a) {}\n"
        "  void g() { f(\"x\"); }\n  void h() { f(\"x\", \"y\"); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/C.java::C.g()", "p/C.java::C.f(String)") in calls
    assert ("p/C.java::C.g()", "p/C.java::C.f(String...)") not in calls
    # `f("x", "y")` chỉ khớp bản varargs.
    assert ("p/C.java::C.h()", "p/C.java::C.f(String...)") in calls


def test_java_varargs_kept_when_fixed_overload_not_sure(tmp_path: Path) -> None:
    # `new Elements(detached)` của jsoup: `Element` có tổ tiên ngoài repo nên không loại chắc
    # được `Elements(Collection)`, nhưng chắc chắn không phải `Elements(int)`; bản varargs
    # (đúng) không được bị bỏ.
    root = _write(tmp_path, {
        "p/Element.java": "package p;\npublic class Element implements Cloneable {}\n",
        "p/Elements.java": ("package p;\nimport java.util.Collection;\n"
                            "public class Elements {\n  public Elements(int n) {}\n"
                            "  public Elements(Collection<Element> c) {}\n"
                            "  public Elements(Element... e) {}\n"
                            "  void g(Element el) { new Elements(el); }\n}\n")})
    calls = _edges(root, CALLS)
    src = "p/Elements.java::Elements.g(Element)"
    assert (src, "p/Elements.java::Elements.<init>(Element...)") in calls
    assert (src, "p/Elements.java::Elements.<init>(int)") not in calls


def test_java_no_edge_to_overload_with_wrong_arity(tmp_path: Path) -> None:
    root = _write(tmp_path, {"p/C.java": (
        "package p;\npublic class C {\n  String toString(boolean b) { return \"\"; }\n"
        "  void g(C c) { c.toString(); }\n}\n")})
    assert ("p/C.java::C.g(C)", "p/C.java::C.toString(boolean)") not in _edges(root, CALLS)


def test_java_private_method_of_superclass_not_inherited(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Base.java": "package p;\npublic class Base { private void h(String s) {} }\n",
        "p/Sub.java": ("package p;\npublic class Sub extends Base {\n  void h(Object o) {}\n"
                       "  void go() { h(\"x\"); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/Sub.java::Sub.go()", "p/Sub.java::Sub.h(Object)") in calls
    assert ("p/Sub.java::Sub.go()", "p/Base.java::Base.h(String)") not in calls


def test_java_varargs_override_is_one_candidate(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Base.java": "package p;\npublic class Base { void log(String... a) {} }\n",
        "p/Sub.java": ("package p;\npublic class Sub extends Base {\n  void log(String[] a) {}\n"
                       "  void go() { log(new String[0]); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/Sub.java::Sub.go()", "p/Sub.java::Sub.log(String[])") in calls
    assert ("p/Sub.java::Sub.go()", "p/Base.java::Base.log(String...)") not in calls


def test_java_method_reference_in_static_block_uses_block_locals(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Helper.java": "package p;\npublic class Helper { public void run() {} }\n",
        "p/App.java": ("package p;\npublic class App {\n"
                       "  static { Helper h = new Helper(); Runnable r = h::run; }\n}\n")})
    assert ("p/App.java::App", "p/Helper.java::Helper.run()") in _edges(root, REFERENCES)


# --- Python -------------------------------------------------------------------------------


def test_python_property_setter_does_not_overwrite_getter_locals(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "def v():\n    pass\n"
        "class A:\n    @property\n    def x(self):\n        v = make()\n        return v()\n"
        "    @x.setter\n    def x(self, value):\n        self._x = value\n"
        "def make():\n    pass\n")})
    g = analyze(root)
    calls = {(e.source, e.target) for e in g.edges if e.kind == CALLS}
    assert ("a.py::A.x", "a.py::make") in calls
    assert ("a.py::A.x", "a.py::v") not in calls
    node = next(n for n in g.nodes if n.id == "a.py::A.x")
    assert (node.line, node.end_line) == (4, 10)  # phủ cả setter


def test_python_overload_node_covers_implementation(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "from typing import overload\n@overload\ndef f(x: int) -> int: ...\n"
        "@overload\ndef f(x: str) -> str: ...\ndef f(x):\n    return x\n"
        "def f2():\n    pass\n")})
    node = next(n for n in analyze(root).nodes if n.id == "a.py::f")
    assert node.end_line == 7
