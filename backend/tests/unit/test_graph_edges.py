"""Cạnh INHERITS và USES_FIXTURE, commit của thư mục, và thuật toán tìm vòng (không cần DB)."""

from pathlib import Path

from explorer.analysis import INHERITS, PIPELINE_VERSION, REFERENCES, USES_FIXTURE, analyze
from explorer.analysis.discover.git_head import read_head_commit
from explorer.store.queries import strongly_connected

SHA = "0123456789abcdef0123456789abcdef01234567"


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def test_inherits_edges_only_for_bases_in_repo(tmp_path: Path) -> None:
    root = _write(tmp_path / "demo", {
        "app/__init__.py": "",
        "app/base.py": "class Base:\n    pass\n",
        "app/impl.py": '''
from pydantic import BaseModel

from .base import Base


class Impl(Base):
    pass


class Deep(Impl, BaseModel):
    pass


class Model(BaseModel):
    pass
''',
    })
    assert _edges(root, INHERITS) == {
        ("app/impl.py::Impl", "app/base.py::Base"),
        ("app/impl.py::Deep", "app/impl.py::Impl"),
    }


def test_fixture_edges_nearest_conftest_wins(tmp_path: Path) -> None:
    fixture = "import pytest\n\n\n@pytest.fixture\ndef db():\n    return 1\n"
    root = _write(tmp_path / "demo", {
        "conftest.py": fixture + "\n\n@pytest.fixture()\ndef client(db):\n    return db\n",
        "tests/conftest.py": fixture,
        "tests/test_a.py": '''
import pytest


@pytest.fixture
def local():
    return 1


def test_near(db):
    pass


def test_far(client, local, tmp_path):
    pass


def helper(db):
    pass


class TestX:
    def test_method(self, db):
        pass
''',
        "other/test_b.py": "def test_root(db):\n    pass\n",
    })
    assert _edges(root, USES_FIXTURE) == {
        # Fixture gần nhất thắng: tests/conftest.py che conftest.py ở gốc.
        ("tests/test_a.py::test_near", "tests/conftest.py::db"),
        ("tests/test_a.py::TestX.test_method", "tests/conftest.py::db"),
        ("other/test_b.py::test_root", "conftest.py::db"),
        # `client` chỉ có ở gốc; fixture trong cùng file; `tmp_path` của pytest không có node.
        ("tests/test_a.py::test_far", "conftest.py::client"),
        ("tests/test_a.py::test_far", "tests/test_a.py::local"),
        # Fixture yêu cầu fixture khác, nhìn từ file chứa nó.
        ("conftest.py::client", "conftest.py::db"),
    }
    # `helper(db)` không phải test cũng không phải fixture: tham số `db` là dữ liệu thường.


def test_no_fixture_edges_without_fixtures(tmp_path: Path) -> None:
    root = _write(tmp_path / "demo", {"test_a.py": "def db():\n    pass\n\n\ndef test_x(db):\n"
                                                   "    pass\n"})
    graph = analyze(root)
    assert not [e for e in graph.edges if e.kind == USES_FIXTURE]
    assert graph.stats["pipeline_version"] == PIPELINE_VERSION


def test_read_head_commit(tmp_path: Path) -> None:
    assert read_head_commit(tmp_path) is None  # không phải repo git

    plain = _write(tmp_path / "plain", {".git/HEAD": "ref: refs/heads/main\n",
                                        ".git/refs/heads/main": SHA + "\n"})
    assert read_head_commit(plain) == SHA

    packed = _write(tmp_path / "packed", {
        ".git/HEAD": "ref: refs/heads/dev\n",
        ".git/packed-refs": f"# pack-refs with: peeled\n{'a' * 40} refs/heads/main\n"
                            f"{SHA} refs/heads/dev\n"})
    assert read_head_commit(packed) == SHA

    detached = _write(tmp_path / "detached", {".git/HEAD": SHA + "\n"})
    assert read_head_commit(detached) == SHA

    # Worktree: `.git` là file trỏ tới thư mục git riêng, refs nằm ở thư mục git chung.
    _write(tmp_path / "main", {".git/refs/heads/feature": SHA + "\n",
                               ".git/worktrees/wt/HEAD": "ref: refs/heads/feature\n",
                               ".git/worktrees/wt/commondir": "../..\n"})
    worktree = _write(tmp_path / "wt", {".git": "gitdir: ../main/.git/worktrees/wt\n"})
    assert read_head_commit(worktree) == SHA


def test_read_head_commit_rejects_bad_content(tmp_path: Path) -> None:
    (tmp_path / "secret").write_text(SHA, encoding="utf-8")
    escape = _write(tmp_path / "escape", {".git/HEAD": "ref: refs/../../secret\n"})
    assert read_head_commit(escape) is None
    outside = _write(tmp_path / "outside", {".git/HEAD": "ref: ../secret\n"})
    assert read_head_commit(outside) is None
    garbage = _write(tmp_path / "garbage", {".git/HEAD": "ref: refs/heads/main\n",
                                            ".git/refs/heads/main": "not a sha\n"})
    assert read_head_commit(garbage) is None
    unborn = _write(tmp_path / "unborn", {".git/HEAD": "ref: refs/heads/main\n"})
    assert read_head_commit(unborn) is None


def test_strongly_connected() -> None:
    assert strongly_connected({}) == []
    assert strongly_connected({"a": ["b"], "b": ["c"], "c": []}) == []
    assert strongly_connected({"a": ["a"]}) == []  # tự import không tính là vòng
    assert strongly_connected({"a": ["b"], "b": ["a"]}) == [["a", "b"]]
    graph = {"a": ["b"], "b": ["c"], "c": ["a", "d"], "d": ["e"], "e": ["d"], "x": ["a"]}
    assert strongly_connected(graph) == [["a", "b", "c"], ["d", "e"]]
    # Chuỗi dài: không vượt giới hạn đệ quy.
    chain = {str(i): [str(i + 1)] for i in range(5000)} | {"5000": ["0"]}
    assert [len(c) for c in strongly_connected(chain)] == [5001]


def test_references_edges_for_functions_used_as_values(tmp_path: Path) -> None:
    root = _write(tmp_path / "demo", {
        "app/__init__.py": "",
        "app/handlers.py": "def on_event():\n    pass\n\n\ndef unused():\n    pass\n\n\n"
                           "class Handler:\n    pass\n",
        "app/main.py": '''
from .handlers import Handler, on_event, unused


def register(callback, kind=None):
    return callback


def setup(unused):
    register(on_event)
    register(callback=on_event, kind=Handler)
    register(unused)


def make():
    def inner():
        pass
    return inner
''',
    })
    assert _edges(root, REFERENCES) == {
        ("app/main.py::setup", "app/handlers.py::on_event"),
        # `return inner`: hàm lồng được trả về như giá trị.
        ("app/main.py::make", "app/main.py::make.inner"),
    }
    # Không có cạnh tới class Handler (truyền class không nói gì về method), và không có
    # cạnh tới hàm `unused`: trong `setup`, `unused` là tham số che tên import.


def test_references_edges_for_any_value_position(tmp_path: Path) -> None:
    """Mọi lần nhắc tới hàm mà không gọi đều là REFERENCES: giá trị trong dict, list, phép gán,
    nhánh `a if c else b`, decorator, `self.m`. Tên ở chỗ đặt tên (tham số, đích gán, tên
    keyword argument, tên thuộc tính sau dấu chấm) và tên đang được gọi thì không."""
    root = _write(tmp_path / "demo", {
        "app/__init__.py": "",
        "app/main.py": '''
def a():
    pass


def b():
    pass


def c():
    pass


def deco(fn):
    return fn


def called():
    pass


def target():
    pass


def kw():
    pass


ROUTES = {"a": a, "list": [b]}


@deco
def run(flag, target=None):
    handler = c if flag else None
    called()
    obj = Box()
    obj.target = 1
    return handler, dict(kw=1)


class Box:
    def start(self):
        return dict(cb=self.on_done)

    def on_done(self):
        pass
''',
    })
    assert _edges(root, REFERENCES) == {
        ("app/main.py", "app/main.py::a"),
        ("app/main.py", "app/main.py::b"),
        ("app/main.py", "app/main.py::deco"),  # `@deco`
        ("app/main.py::run", "app/main.py::c"),
        ("app/main.py::Box.start", "app/main.py::Box.on_done"),
    }
    # `called()` là lời gọi; `target=None` là tên tham số; `obj.target` là tên thuộc tính;
    # `kw=1` là tên keyword argument: không cái nào là REFERENCES.


def test_read_head_commit_searches_parent_directories(tmp_path: Path) -> None:
    repo = _write(tmp_path / "repo", {".git/HEAD": "ref: refs/heads/main\n",
                                      ".git/refs/heads/main": SHA + "\n",
                                      "backend/src/a.py": "x = 1\n"})
    assert read_head_commit(repo / "backend" / "src") == SHA


def test_unittest_style_tests_are_detected(tmp_path: Path) -> None:
    root = _write(tmp_path / "demo", {
        "app/__init__.py": "",
        "app/support.py": "from unittest import TestCase\n\n\nclass AppTestCase(TestCase):\n"
                          "    def test_helper_named_like_test(self):\n        pass\n",
        # tests.py: unittest tìm thấy (mẫu test*.py) dù pytest mặc định thì không.
        "app/tests.py": '''
import unittest

from .support import AppTestCase


class BasicTests(unittest.TestCase):
    def test_direct(self):
        pass

    def setUp(self):
        pass


class InheritedTests(AppTestCase):
    def test_through_repo_base(self):
        pass


class Plain:
    def test_not_a_test(self):
        pass
''',
        "tests/test_mixed.py": '''
from django.test import SimpleTestCase


class ViewChecks(SimpleTestCase):
    def test_external_base(self):
        pass


def test_function():
    pass
''',
        "tests/fixtures/sample/tests.py": "from unittest import TestCase\n\n\n"
                                          "class T(TestCase):\n    def test_x(self):\n"
                                          "        pass\n",
    })
    graph = analyze(root)
    assert {n.id for n in graph.nodes if n.is_test} == {
        "app/tests.py::BasicTests.test_direct",
        "app/tests.py::InheritedTests.test_through_repo_base",
        "tests/test_mixed.py::ViewChecks.test_external_base",
        "tests/test_mixed.py::test_function",
    }
    assert graph.stats["tests"] == 4
    # Không tính: method test* của class thường; class TestCase trong file không phải file
    # test (app/support.py); setUp; và mọi thứ dưới thư mục fixtures. Lưu ý file tên
    # `testing.py` thì khớp mẫu `test*.py` của unittest và sẽ được tính.
