"""Lỗi P2 của đợt kiểm toán bộ phân tích: các ca mất cạnh và giới hạn quét tính sai.

Mỗi test là một ca tái hiện nhỏ; trước khi sửa, cạnh được kiểm tra không có (hoặc quét lỗi).
"""

from pathlib import Path

from explorer.analysis import CALLS, IMPORTS, INHERITS, analyze
from explorer.analysis.discover import ScanLimits


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def test_ts_parenthesized_receiver(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.ts": (
        "class S { run() {} }\n"
        "function g(x: unknown) { (x as S).run(); }\n"
        "async function h() { (await (new S())).run(); }\n")})
    calls = _edges(root, CALLS)
    assert ("a.ts::g", "a.ts::S.run") in calls
    assert ("a.ts::h", "a.ts::S.run") in calls


def test_ts_dotted_namespace(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "a.ts": ("namespace A.B.C { export function f() {} }\n"
                 "function g() { A.B.C.f(); }\n"),
        "b.ts": "export namespace X.Y { export function h() {} }\n",
        "c.ts": "import { X } from './b';\nfunction k() { X.Y.h(); }\n"})
    calls = _edges(root, CALLS)
    assert ("a.ts::g", "a.ts::A.B.C.f") in calls
    assert ("c.ts::k", "b.ts::X.Y.h") in calls


def test_ts_catch_all_paths_fall_back_to_packages(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "tsconfig.json": ('{"compilerOptions": {"baseUrl": ".", '
                          '"paths": {"*": ["src/*"], "@/*": ["lib/*"]}}}'),
        "src/helpers.ts": "export function u() {}\n",
        "src/a.ts": ("import { u } from 'helpers';\nimport { z } from 'zod';\n"
                     "import { q } from '@/nothere';\n"
                     "export function f() { u(); z.string(); q(); }\n")})
    graph = analyze(root)
    assert ("src/a.ts::f", "src/helpers.ts::u") in {
        (e.source, e.target) for e in graph.edges if e.kind == CALLS}
    # `zod` không có file trong repo: external như khi không có `paths`, không phải lỗi.
    # Alias có tiền tố `@/` mà không có file vẫn báo missing_module.
    assert graph.stats["calls_by_via"].get("import_external") == 1
    assert graph.stats["calls_by_reason"] == {"missing_module": 1}


def test_java_static_field_and_enum_constant_receivers(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "p/Order.java": ("package p;\npublic class Order {\n"
                         "  static Helper HELPER = new Helper();\n"
                         "  public static class Inner { public static void s() {} }\n"
                         "  void go() { Order.HELPER.doWork(); Color.RED.toHex();"
                         " Order.Inner.s(); }\n}\n"),
        "p/Helper.java": "package p;\npublic class Helper { void doWork() {} }\n",
        "p/Color.java": ("package p;\npublic enum Color { RED, GREEN;\n"
                         "  String toHex() { return \"\"; } }\n")})
    calls = _edges(root, CALLS)
    assert ("p/Order.java::Order.go()", "p/Helper.java::Helper.doWork()") in calls
    assert ("p/Order.java::Order.go()", "p/Color.java::Color.toHex()") in calls
    assert ("p/Order.java::Order.go()", "p/Order.java::Order.Inner.s()") in calls


def test_python_generic_base_class(tmp_path: Path) -> None:
    root = _write(tmp_path, {"a.py": (
        "from typing import Generic, TypeVar\nT = TypeVar('T')\n"
        "class BaseRepo(Generic[T]):\n    def save(self):\n        pass\n"
        "class User:\n    pass\n"
        "class UserRepo(BaseRepo[User]):\n    def go(self):\n        self.save()\n")})
    graph = analyze(root)
    assert ("a.py::UserRepo", "a.py::BaseRepo") in {
        (e.source, e.target) for e in graph.edges if e.kind == INHERITS}
    # `self.save()` resolve qua lớp cha (via self, mức high), không phải đoán theo tên.
    assert graph.stats["calls_by_via"].get("self") == 1


def test_python_dotted_import_creates_file_edge(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "main.py": "import pkg.sub.helper\npkg.sub.helper.f()\n",
        "pkg/__init__.py": "", "pkg/sub/__init__.py": "",
        "pkg/sub/helper.py": "def f():\n    pass\n"})
    assert ("main.py", "pkg/sub/helper.py") in _edges(root, IMPORTS)


def test_language_skip_dirs_do_not_count_toward_limits(tmp_path: Path) -> None:
    files = {f".next/chunk{i}.js": "function a() {}\n" for i in range(30)}
    files[".next/tool.py"] = "def t():\n    pass\n"  # Python không bỏ qua `.next/`
    files["src/a.ts"] = "export function f() {}\n"
    graph = analyze(_write(tmp_path, files), limits=ScanLimits(max_files=5))
    assert sorted(n.id for n in graph.nodes if n.kind == "file") == [".next/tool.py",
                                                                      "src/a.ts"]
