"""Kiểm toán vòng 4 của bộ phân tích: lỗi phát sinh trong commit 0f96049 và các mục còn lại
(vòng `import type`, mảng vào varargs, FQN có wildcard import ngoài, lớp cha đoán theo tên)."""

from pathlib import Path

from explorer.analysis import CALLS, INHERITS, OVERRIDES, analyze
from explorer.analysis.languages.java import extract, new_parser
from explorer.analysis.resolve.java_resolver import JavaIndex


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def test_ts_type_only_reexport_cycle_terminates(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.ts": "import type { Foo } from './b';\nexport type { Foo };\n",
        "b.ts": "import type { Foo } from './a';\nexport type { Foo };\n",
        "m.ts": "import type { Foo } from './a';\nfunction g(x: Foo) { x.run(); }\n"})
    analyze(root)  # trước khi sửa: RecursionError


def test_java_array_argument_picks_varargs_overload(tmp_path: Path) -> None:
    root = _write(tmp_path, {"p/C.java": (
        "package p;\npublic class C {\n  void log(Object o) {}\n  void log(String... a) {}\n"
        "  void g(String[] arr) { log(arr); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("p/C.java::C.g(String[])", "p/C.java::C.log(String...)") in calls
    assert ("p/C.java::C.g(String[])", "p/C.java::C.log(Object)") not in calls


def test_java_fully_qualified_name_with_external_wildcard_import() -> None:
    src = b"package p;\nimport java.util.*;\npublic class Clock {}\n"
    jf = extract(new_parser().parse(src), "p/Clock.java", src)
    ix = JavaIndex([jf])
    instant = ix.resolve_type("java.time.Instant", jf, None)
    assert instant is not None and instant.fqn == "java.time.Instant"
    entry = ix.resolve_type("Map.Entry", jf, None)
    assert entry is not None and entry.fqn == "java.util.Map.Entry"


def test_java_overrides_with_duplicate_fqn_across_modules(tmp_path: Path) -> None:
    a = "mod-a/src/main/java/com/x/"
    b = "mod-b/src/main/java/com/x/"
    root = _write(tmp_path, {
        a + "Base.java": "package com.x;\npublic class Base { void run() {} }\n",
        b + "Base.java": ("package com.x;\npublic class Base extends Root { void run() {} }\n"),
        b + "Root.java": "package com.x;\npublic class Root { void run() {} }\n",
        b + "App.java": "package com.x;\npublic class App extends Base { void run() {} }\n"})
    overrides = _edges(root, OVERRIDES)
    assert (b + "App.java::App.run()", b + "Base.java::Base.run()") in overrides
    assert (b + "Base.java::Base.run()", b + "Root.java::Root.run()") in overrides


def test_python_base_class_not_guessed_by_name(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.py": "class A(Base):\n    pass\n",
        "b.py": "class Base:\n    pass\n",
        "c.py": "from b import Base\nclass C(Base):\n    pass\n"})
    inherits = _edges(root, INHERITS)
    assert ("a.py::A", "b.py::Base") not in inherits
    assert ("c.py::C", "b.py::Base") in inherits
