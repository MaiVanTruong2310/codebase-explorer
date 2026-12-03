"""Lỗi P0 của đợt kiểm toán bộ phân tích: một file lạ không được làm hỏng cả lần quét.

Mỗi test là một ca tái hiện nhỏ: trước khi sửa, ca TS tạo cạnh/cha trỏ tới node không tồn tại
(khoá ngoại của bảng `edges` từ chối khi ghi), ca Python ném RecursionError.
"""

from pathlib import Path

from explorer.analysis import CALLS, analyze
from explorer.analysis.graph import GraphBuilder, Node, Ref
from explorer.analysis.kinds import FUNCTION
from explorer.analysis.parsing.python import extract_source
from explorer.analysis.resolve.call_resolver import RepoIndex


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _assert_consistent(root: Path) -> set[tuple[str, str]]:
    graph = analyze(root)
    ids = {n.id for n in graph.nodes}
    assert all(e.source in ids and e.target in ids for e in graph.edges)
    assert all(n.parent is None or n.parent in ids for n in graph.nodes)
    assert graph.stats["dangling_dropped"] == {"edges": 0, "refs": 0, "node_parents": 0}
    return {(e.source, e.target) for e in graph.edges if e.kind == CALLS}


def test_ts_namespace_merged_with_function(tmp_path: Path) -> None:
    calls = _assert_consistent(_write(tmp_path, {"a.ts": (
        "namespace Foo { export function x() {} }\n"
        "function Foo() { helper(); Foo.x(); }\n"
        "function helper() {}\n"
        "function Bar() { Bar.y(); }\n"
        "namespace Bar { export function y() {} }\n")}))
    assert ("a.ts::Foo", "a.ts::helper") in calls
    assert ("a.ts::Foo", "a.ts::Foo.x") in calls
    assert ("a.ts::Bar", "a.ts::Bar.y") in calls


def test_ts_namespace_merged_with_class(tmp_path: Path) -> None:
    calls = _assert_consistent(_write(tmp_path, {"a.ts": (
        "namespace Foo { export function z() {} }\n"
        "class Foo { m() { Foo.z(); } }\n")}))
    assert ("a.ts::Foo.m", "a.ts::Foo.z") in calls


def test_python_field_from_self_returning_chain_does_not_recurse(tmp_path: Path) -> None:
    calls = _assert_consistent(_write(tmp_path, {"a.py": (
        "class A:\n    b = a.b.make()\n    def make(self):\n        return A()\n"
        "    def run(self):\n        pass\n\n"
        "a = A()\na.b.run()\n")}))
    assert ("a.py", "a.py::A.run") in calls


def test_python_star_import_cycle_does_not_recurse(tmp_path: Path) -> None:
    _assert_consistent(_write(tmp_path, {
        "a.py": "from b import *\nX = Y\n",
        "b.py": "from a import *\nY = X\n",
        "c.py": "from a import X\nX.run()\n"}))


def test_package_suffix_order_does_not_depend_on_set_order() -> None:
    # File đưa vào theo thứ tự ngược: thứ tự ứng viên phải theo tên, không theo thứ tự lặp.
    files = [extract_source("def f():\n    pass\n", f"{p}/utils.py") for p in ("z", "m", "a")]
    index = RepoIndex(files)
    assert index.module_suffix["utils"] == ["a.utils", "m.utils", "z.utils"]


def test_builder_drops_dangling_edges_and_refs() -> None:
    b = GraphBuilder("demo")
    b.add_file("a.py", 3, False, "python")
    b.add_node(Node("a.py::f", FUNCTION, "f", "a.py", "a.py", qualname="f"))
    b.add_node(Node("a.py::C.m", FUNCTION, "m", "a.py", "a.py::C", qualname="C.m"))
    b.edge("a.py::f", "a.py::missing", CALLS, "high", 1)
    b.edge("a.py::f", "a.py::C.m", CALLS, "high", 2)
    b.add_ref(Ref("a.py::gone", 1, "g", "name", ["a.py::f"]))
    b.add_ref(Ref("a.py::f", 2, "h", "name", ["a.py::missing"]))
    b.add_ref(Ref("a.py::f", 3, "k", "name", ["a.py::C.m", "a.py::missing"]))
    graph = b.build()
    assert [(e.source, e.target) for e in graph.edges] == [("a.py::f", "a.py::C.m")]
    assert [(r.name, r.candidates) for r in graph.refs] == [("k", ["a.py::C.m"])]
    assert {n.id: n.parent for n in graph.nodes}["a.py::C.m"] == "a.py"
    assert graph.stats["dangling_dropped"] == {"edges": 1, "refs": 2, "node_parents": 1}
