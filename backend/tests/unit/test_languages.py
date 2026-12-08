"""Khung đa ngôn ngữ: discover theo đuôi file, đăng ký ngôn ngữ, và GraphBuilder dùng chung."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from explorer.analysis import CALLS, FILE, analyze
from explorer.analysis.discover import RepoTooLargeError, ScanLimits, list_source_files
from explorer.analysis.graph import GraphBuilder, Node, def_node_id
from explorer.analysis.kinds import FUNCTION
from explorer.analysis.languages import LANGUAGES, PythonLanguage, SourceText, language_for


class _FakeLanguage:
    """Ngôn ngữ giả: mỗi file `.fake` thành một hàm `main`, và `main` gọi `save` nếu file có
    chữ "save". Dùng để kiểm pipeline mà không cần grammar thật."""

    name = "fake"
    extensions = frozenset({".fake"})
    skip_dirs = frozenset({"gen"})

    def __init__(self) -> None:
        self.seen: list[str] = []

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        defs: dict[str, str] = {}
        for s in sources:
            self.seen.append(s.rel_path)
            builder.add_file(s.rel_path, 1, False, self.name)
            for fn in ("main", "save"):
                node_id = def_node_id(s.rel_path, fn)
                builder.add_node(Node(node_id, FUNCTION, fn, s.rel_path, s.rel_path,
                                      qualname=fn, line=1, end_line=1))
                defs.setdefault(fn, node_id)
        for s in sources:
            if b"save" in s.data:
                builder.edge(def_node_id(s.rel_path, "main"), defs["save"], CALLS, "high", 1)


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_list_source_files_filters_by_extension(tmp_path: Path) -> None:
    _write(tmp_path, {"a.py": "", "b.fake": "", "c.txt": "", "node_modules/d.fake": ""})
    listing = list_source_files(tmp_path, (".py", ".fake"))
    assert [f.rel_path for f in listing.files] == ["a.py", "b.fake"]


def test_limit_counts_every_language(tmp_path: Path) -> None:
    _write(tmp_path, {"a.py": "", "b.fake": ""})
    with pytest.raises(RepoTooLargeError, match="file .fake/.py"):
        list_source_files(tmp_path, (".py", ".fake"), ScanLimits(max_files=1))


def test_language_for_uses_extension() -> None:
    langs = (PythonLanguage(), _FakeLanguage())
    assert language_for("pkg/a.py", langs) is langs[0]
    assert language_for("pkg/b.fake", langs) is langs[1]
    assert language_for("pkg/c.java", langs) is None
    assert [lang.name for lang in LANGUAGES] == ["python", "java", "typescript", "csharp", "go"]


def test_language_skip_dirs_only_apply_to_that_language(tmp_path: Path) -> None:
    _write(tmp_path, {"gen/a.py": "def f():\n    pass\n", "gen/b.fake": "", "c.fake": ""})
    fake = _FakeLanguage()
    graph = analyze(tmp_path, languages=(PythonLanguage(), fake))
    assert fake.seen == ["c.fake"]
    assert graph.stats["files_by_language"] == {"fake": 1, "python": 1}


def test_mixed_repo_has_no_cross_language_edges(tmp_path: Path) -> None:
    """Hàm `save` có ở cả hai ngôn ngữ; lời gọi `save()` của Python không được nối sang file
    của ngôn ngữ kia và ngược lại."""
    _write(tmp_path, {
        "app/store.py": "def save():\n    pass\n",
        "app/main.py": "from app.store import save\n\ndef main():\n    save()\n",
        "svc/Main.fake": "save",
    })
    fake = _FakeLanguage()
    graph = analyze(tmp_path, languages=(PythonLanguage(), fake))

    assert fake.seen == ["svc/Main.fake"]
    assert graph.stats["files_by_language"] == {"fake": 1, "python": 2}
    assert graph.stats["python_files"] == 2
    files = {n.id for n in graph.nodes if n.kind == FILE}
    assert files == {"app/main.py", "app/store.py", "svc/Main.fake"}

    calls = {(e.source, e.target) for e in graph.edges if e.kind == CALLS}
    assert ("app/main.py::main", "app/store.py::save") in calls
    assert ("svc/Main.fake::main", "svc/Main.fake::save") in calls
    for source, target in calls:
        assert source.split("::")[0].endswith(".py") == target.split("::")[0].endswith(".py")


def test_python_only_stats_unchanged_shape(tmp_path: Path) -> None:
    _write(tmp_path, {"a.py": "def f():\n    pass\n"})
    graph = analyze(tmp_path)
    assert graph.stats["python_files"] == 1
    assert graph.stats["files_by_language"] == {"python": 1}
