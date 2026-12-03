"""Kiểm toán vòng 2 của bộ phân tích: vá chưa khép kín từ đợt trước (nhóm I) và lỗi mới mức
High (nhóm II). Mỗi test là một ca tái hiện nhỏ; trước khi sửa, cạnh được kiểm tra thiếu hoặc
sai."""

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


PET = "package p;\npublic class Pet { public String getName() { return \"\"; } }\n"


# --- Python -------------------------------------------------------------------------------


def test_python_annotation_uses_function_level_import(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.py": ("from pkg_a import Repo\ndef f():\n    from pkg_b import Repo\n"
                 "    r: Repo = get_it()\n    r.save()\n"
                 "def g():\n    r: Repo = get_it()\n    r.save()\n"),
        "pkg_a.py": "class Repo:\n    def save(self):\n        pass\n",
        "pkg_b.py": "class Repo:\n    def save(self):\n        pass\n"})
    calls = _edges(root, CALLS)
    assert ("a.py::f", "pkg_b.py::Repo.save") in calls
    assert ("a.py::f", "pkg_a.py::Repo.save") not in calls
    assert ("a.py::g", "pkg_a.py::Repo.save") in calls


def test_python_class_attribute_of_imported_class(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "other.py": "class Inner:\n    def run(self):\n        pass\nclass Outer:\n"
                    "    inner = Inner()\n",
        "main.py": "from other import Outer\ndef f():\n    Outer.inner.run()\n"})
    assert ("main.py::f", "other.py::Inner.run") in _edges(root, CALLS)


def test_python_nested_class_member(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "class Outer:\n    class Inner:\n        @staticmethod\n        def run():\n"
        "            pass\n    def m(self):\n        self.Inner.run()\n"
        "def f():\n    Outer.Inner.run()\n"),
        "b.py": "class Other:\n    def run(self):\n        pass\n"})
    calls = _edges(root, CALLS)
    assert ("a.py::f", "a.py::Outer.Inner.run") in calls
    assert ("a.py::Outer.m", "a.py::Outer.Inner.run") in calls
    assert ("a.py::Outer.m", "b.py::Other.run") not in calls


# --- Java ---------------------------------------------------------------------------------


def test_java_unqualified_record_accessor_chain(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Pet.java": PET,
        "p/Owner.java": ("package p;\npublic record Owner(Pet pet) {\n"
                         "  String a() { return pet().getName(); }\n"
                         "  class In { String b() { return pet().getName(); } }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/Owner.java::Owner.a()", "p/Pet.java::Pet.getName()") in calls
    assert ("p/Owner.java::Owner.In.b()", "p/Pet.java::Pet.getName()") in calls


def test_java_static_field_through_fully_qualified_name(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "com/app/Order.java": ("package com.app;\npublic class Order {\n"
                               "  public static Helper HELPER = new Helper();\n}\n"),
        "com/app/Helper.java": ("package com.app;\n"
                                "public class Helper { public void doWork() {} }\n"),
        "other/Use.java": ("package other;\npublic class Use {\n"
                           "  void go() { com.app.Order.HELPER.doWork(); }\n}\n")})
    assert ("other/Use.java::Use.go()", "com/app/Helper.java::Helper.doWork()") in _edges(
        root, CALLS)


def test_java_init_block_local_does_not_hide_field(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Helper.java": "package p;\npublic class Helper { String format() { return \"\"; } }\n",
        "p/Other.java": "package p;\npublic class Other { String format() { return \"\"; } }\n",
        "p/App.java": ("package p;\npublic class App {\n  Helper h = new Helper();\n"
                       "  String s = h.format();\n"
                       "  static { Other h = new Other(); h.format(); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/App.java::App", "p/Helper.java::Helper.format()") in calls
    # Lời gọi trong khối static vẫn thấy biến cục bộ của khối.
    assert ("p/App.java::App", "p/Other.java::Other.format()") in calls


def test_java_duplicate_fqn_across_modules(tmp_path: Path) -> None:
    a = "mod-a/src/main/java/com/x/"
    b = "mod-b/src/main/java/com/x/"
    root = _write(tmp_path, {
        a + "App.java": ("package com.x;\npublic class App extends Base {\n"
                         "  void run() { new Util().go(); }\n}\n"),
        a + "Util.java": "package com.x;\npublic class Util { void go() {} }\n",
        a + "Base.java": "package com.x;\npublic class Base {}\n",
        b + "App.java": ("package com.x;\npublic class App extends Base {\n"
                         "  void run() { new Util().go(); this.run(); }\n}\n"),
        b + "Util.java": "package com.x;\npublic class Util { void go() {} }\n",
        b + "Base.java": "package com.x;\npublic class Base {}\n"})
    g = analyze(root)
    calls = {(e.source, e.target) for e in g.edges if e.kind == CALLS}
    inherits = {(e.source, e.target) for e in g.edges if e.kind == "INHERITS"}
    assert (a + "App.java::App.run()", a + "Util.java::Util.go()") in calls
    # Module thứ hai có cạnh của riêng nó, tới type cùng module.
    assert (b + "App.java::App.run()", b + "Util.java::Util.go()") in calls
    assert (b + "App.java::App.run()", b + "App.java::App.run()") in calls
    assert (b + "App.java::App.run()", a + "Util.java::Util.go()") not in calls
    assert (b + "App.java::App", b + "Base.java::Base") in inherits


# --- TypeScript ---------------------------------------------------------------------------


def test_ts_dotted_namespace_merged_with_function(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "function A() {}\nnamespace A.B { export function f() {} }\n"
        "function g() { A.B.f(); }\n")})
    assert ("a.ts::g", "a.ts::A.B.f") in _edges(root, CALLS)


def test_ts_destructuring_default_values_are_visited(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "function getPort() { return 1; }\nconst defaultH = () => 1;\n"
        "function f(cfg: any) { const { h = defaultH, p = getPort() } = cfg;"
        " const [x = getPort()] = cfg; }\n")})
    g = analyze(root)
    calls = {(e.source, e.target) for e in g.edges if e.kind == CALLS}
    refs = {(e.source, e.target) for e in g.edges if e.kind == REFERENCES}
    assert ("a.ts::f", "a.ts::getPort") in calls
    assert ("a.ts::f", "a.ts::defaultH") in refs


def test_ts_export_equals_object_and_require(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "core.ts": "function parse() {}\nfunction format() {}\nexport = { parse, format };\n",
        "re.ts": "export = require('./core');\n",
        "main.ts": ("import mod = require('./core');\nimport re = require('./re');\n"
                    "function g() { mod.parse(); }\nfunction h() { re.format(); }\n")})
    calls = _edges(root, CALLS)
    assert ("main.ts::g", "core.ts::parse") in calls
    assert ("main.ts::h", "core.ts::format") in calls


def test_ts_mixin_call_in_extends(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "function PartialType(b: any) { return b; }\nclass CreateUserDto {}\n"
        "class UpdateUserDto extends PartialType(CreateUserDto) {}\n"
        "function f() { return class extends PartialType(CreateUserDto) {}; }\n")})
    calls = _edges(root, CALLS)
    assert ("a.ts", "a.ts::PartialType") in calls
    assert ("a.ts::f", "a.ts::PartialType") in calls


def test_ts_hook_with_factory_call(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.test.ts": (
        "function createFixture(d: any) { return () => {}; }\nconst db = 1;\n"
        "beforeEach(createFixture(db));\nit('x', () => {});\n")})
    assert ("a.test.ts::beforeEach", "a.test.ts::createFixture") in _edges(root, CALLS)
