"""Đường ống analyze() trên một repo tự tạo: node, cạnh CALLS/IMPORTS, độ tin cậy."""

import json
from pathlib import Path

import pytest

from explorer.analysis import CALLS, IMPORTS, ROOT_ID, Graph, analyze
from explorer.analysis.discover import (
    RepoTooLargeError,
    ScanLimits,
    list_python_files,
    list_source_files,
)
from explorer.analysis.graph import MAX_AMBIGUOUS_CANDIDATES

FILES = {
    "app/__init__.py": "from .core import Engine\n",
    "app/core.py": '''
from .util import helper

class Base:
    def run(self):
        return 1

class Engine(Base):
    def run(self):
        helper()
        helper()
        return super().run()

def make():
    return Engine()
''',
    "app/util.py": '''
def helper():
    return 1

class A:
    def save(self):
        pass

class B:
    def save(self):
        pass
''',
    "main.py": '''
from app.core import make

def main(obj):
    make()
    obj.save()

main(None)
''',
}


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")


def _edges(graph: Graph, kind: str) -> dict[tuple[str, str], tuple[str | None, list[int]]]:
    return {(e.source, e.target): (e.confidence, e.lines) for e in graph.edges if e.kind == kind}


@pytest.fixture()
def graph(tmp_path: Path) -> Graph:
    repo = tmp_path / "demo"
    _write(repo, FILES)
    _write(repo, {".venv/lib/skip.py": "x = 1\n", "broken.py": "def oops(:\n  pass\n"})
    return analyze(repo)


def test_nodes_tree(graph: Graph) -> None:
    nodes = {n.id: n for n in graph.nodes}
    assert nodes[ROOT_ID].name == "demo" and nodes[ROOT_ID].parent is None
    assert nodes["app"].parent == ROOT_ID
    assert nodes["app/core.py"].parent == "app"
    assert nodes["main.py"].parent == ROOT_ID
    method = nodes["app/core.py::Engine.run"]
    assert (method.kind, method.parent, method.qualname) == ("method", "app/core.py::Engine",
                                                             "Engine.run")
    assert (method.line, method.end_line) == (9, 12)
    assert nodes["broken.py"].has_error
    assert not any(".venv" in n.id for n in graph.nodes)
    assert graph.stats["parse_error_files"] == ["broken.py"]


def test_call_edges_and_confidence(graph: Graph) -> None:
    calls = _edges(graph, CALLS)
    # Hai lời gọi helper() gộp thành một cạnh, giữ cả hai dòng.
    assert calls[("app/core.py::Engine.run", "app/util.py::helper")] == ("high", [10, 11])
    assert calls[("app/core.py::Engine.run", "app/core.py::Base.run")][0] == "high"  # super()
    assert calls[("app/core.py::make", "app/core.py::Engine")][0] == "high"
    assert calls[("main.py::main", "app/core.py::make")][0] == "high"
    # obj.save() có hai ứng viên: hai cạnh low.
    assert calls[("main.py::main", "app/util.py::A.save")][0] == "low"
    assert calls[("main.py::main", "app/util.py::B.save")][0] == "low"
    # Lời gọi cấp module có nguồn là node file.
    assert calls[("main.py", "main.py::main")] == ("high", [8])


def test_import_edges(graph: Graph) -> None:
    imports = set(_edges(graph, IMPORTS))
    assert imports == {("app/__init__.py", "app/core.py"), ("app/core.py", "app/util.py"),
                       ("main.py", "app/core.py")}


def test_ambiguous_with_too_many_candidates_becomes_ref(tmp_path: Path) -> None:
    n = MAX_AMBIGUOUS_CANDIDATES + 1
    classes = "".join(f"class C{i}:\n    def get(self):\n        pass\n" for i in range(n))
    _write(tmp_path, {"m.py": classes + "def f(o):\n    o.get()\n"})
    graph = analyze(tmp_path)
    assert not [e for e in graph.edges if e.kind == CALLS]
    assert len(graph.refs) == graph.stats["refs"] == 1
    ref = graph.refs[0]
    assert (ref.source, ref.line, ref.name, ref.via) == ("m.py::f", 3 * n + 2, "get", "name")
    assert ref.candidates == [f"m.py::C{i}.get" for i in range(n)]


def test_method_name_shadowing_builtin_is_low(tmp_path: Path) -> None:
    # Store.append là method `append` duy nhất trong repo; items.append() là list.append.
    _write(tmp_path, {"m.py": '''
class Store:
    def append(self, x):
        pass

    def flush(self):
        pass

def f(items, store):
    items.append(1)
    store.flush()
'''})
    calls = _edges(analyze(tmp_path), CALLS)
    assert calls[("m.py::f", "m.py::Store.append")][0] == "low"
    # flush không phải method builtin: vẫn medium (đoán theo tên, một ứng viên).
    assert calls[("m.py::f", "m.py::Store.flush")][0] == "medium"


def test_graph_json_has_no_code_or_absolute_path(graph: Graph, tmp_path: Path) -> None:
    text = json.dumps(graph.to_dict())
    assert str(tmp_path) not in text and str(tmp_path).replace("\\", "\\\\") not in text
    assert "return 1" not in text


def test_limits(tmp_path: Path) -> None:
    _write(tmp_path, {"a.py": "x = 1\n", "b.py": "y = 2\n", "big.py": "#" * 100 + "\n"})
    listing = list_python_files(tmp_path, ScanLimits(max_file_bytes=50))
    assert [f.rel_path for f in listing.files] == ["a.py", "b.py"]
    assert listing.skipped_large == ["big.py"]
    with pytest.raises(RepoTooLargeError):
        list_python_files(tmp_path, ScanLimits(max_files=1))


def test_not_a_directory(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        analyze(tmp_path / "missing")


def test_stats_calls_by_via_and_reason(graph: Graph) -> None:
    stats = graph.stats
    assert "calls_by_via" in stats
    assert "calls_by_reason" in stats
    assert isinstance(stats["calls_by_via"], dict)
    assert isinstance(stats["calls_by_reason"], dict)
    assert stats["calls_by_via"].get("import", 0) > 0
    assert stats["calls_by_via"].get("scope", 0) > 0

    d = graph.to_dict()
    assert "calls_by_via" in d["stats"]
    assert "calls_by_reason" in d["stats"]
    assert d["stats"]["calls_by_via"] == stats["calls_by_via"]
    assert d["stats"]["calls_by_reason"] == stats["calls_by_reason"]


def test_stats_calls_by_reason_unresolved(tmp_path: Path) -> None:
    _write(tmp_path, {"m.py": "def f():\n    unknown_func()\n"})
    graph = analyze(tmp_path)
    assert "no_definition" in graph.stats["calls_by_reason"]
    assert graph.stats["calls_by_reason"]["no_definition"] == 1



def test_star_import_in_init_does_not_hide_submodule(tmp_path: Path) -> None:
    """`pkg/__init__.py` chỉ có `from .helpers import *` (không định nghĩa `sub`): cạnh IMPORTS
    của `from app.pkg import sub` vẫn trỏ tới `app/pkg/sub.py`, và `sub.work()` resolve."""
    repo = tmp_path / "demo"
    _write(repo, {
        "app/__init__.py": "",
        "app/pkg/__init__.py": "from .helpers import *\n",
        "app/pkg/helpers.py": "def util():\n    pass\n",
        "app/pkg/sub.py": "def work():\n    pass\n",
        "app/use.py": "from app.pkg import sub\n\ndef f():\n    sub.work()\n",
    })
    g = analyze(repo)
    imports = set(_edges(g, IMPORTS))
    assert ("app/use.py", "app/pkg/sub.py") in imports
    assert ("app/use.py", "app/pkg/__init__.py") not in imports
    assert ("app/use.py::f", "app/pkg/sub.py::work") in set(_edges(g, CALLS))


def test_config_files_and_total_bytes_are_capped(tmp_path: Path) -> None:
    """File cấu hình không tính vào max_files nên có trần riêng; tổng dung lượng bị chặn để
    nội dung đọc vào RAM không vượt ngân sách."""
    for i in range(3):
        (tmp_path / f"d{i}").mkdir()
        (tmp_path / f"d{i}" / "tsconfig.json").write_text("{}", encoding="utf-8")
    def cfg(name: str) -> bool:
        return name == "tsconfig.json"

    assert len(list_source_files(tmp_path, (".py",), is_config=cfg).configs) == 3
    with pytest.raises(RepoTooLargeError, match="cấu hình"):
        list_source_files(tmp_path, (".py",), ScanLimits(max_configs=2), is_config=cfg)

    (tmp_path / "a.py").write_text("x = 1\n" * 10, encoding="utf-8")
    (tmp_path / "b.py").write_text("y = 2\n" * 10, encoding="utf-8")
    with pytest.raises(RepoTooLargeError, match="MB"):
        list_source_files(tmp_path, (".py",), ScanLimits(max_total_bytes=100))

