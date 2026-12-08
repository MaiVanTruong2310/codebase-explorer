"""Tổng quan kiến trúc, ứng viên code chết, ánh xạ dòng sửa, và metadata lần quét, trên
Postgres thật.

Giá trị mong đợi suy ra từ mã nguồn của repo mẫu (FILES bên dưới), không chép từ kết quả
chạy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.analysis import PIPELINE_VERSION
from explorer.api.main import create_app
from explorer.store.db import make_session_factory
from explorer.store.queries import (
    DEAD_CODE_LIMITATIONS,
    FileChange,
    architecture,
    changes,
    dead_code,
    impact,
)
from explorer.store.queries import tests_for as linked_tests
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import RepoScope, create_repo, dev_context, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]

SHA = "89abcdef0123456789abcdef0123456789abcdef"
FIXTURE_DB = "import pytest\n\nfrom app.db import connect\n\n\n@pytest.fixture\ndef db():\n" \
             "    return connect()\n"

FILES = {
    # Giả lập repo git để kiểm tra commit được ghi lại.
    ".git/HEAD": "ref: refs/heads/main\n",
    ".git/refs/heads/main": SHA + "\n",
    "conftest.py": FIXTURE_DB + "\n\n@pytest.fixture\ndef client(db):\n    return db\n",
    "app/__init__.py": "",
    # connect: dòng 1-2; unused: dòng 5-6.
    "app/db.py": "def connect():\n    return 1\n\n\ndef unused():\n    return 2\n",
    "app/base.py": '''
class Base:
    def run(self):
        return self.step()

    def step(self):
        return 0

    @property
    def name(self):
        return "x"
''',
    # Impl: dòng 4-9; step: dòng 5-6; extra: dòng 8-9.
    "app/impl.py": "from .base import Base\n\n\nclass Impl(Base):\n    def step(self):\n"
                   "        return 1\n\n    def extra(self):\n        return 2\n",
    # Hai file import lẫn nhau.
    "app/a.py": "from . import b\n\n\ndef fa():\n    return b.fb()\n",
    "app/b.py": "from . import a\n\n\ndef fb():\n    return 1\n\n\ndef fb2():\n"
                "    return a.fa()\n",
    "app/cli.py": "from .db import connect\n\n\ndef main():\n    return connect()\n\n\n"
                  "X = connect()\n",
    # Fixture `db` ở đây che fixture `db` của conftest.py gốc, và không gọi connect.
    "tests/conftest.py": "import pytest\n\n\n@pytest.fixture\ndef db():\n    return 0\n",
    # test_query: dòng 1-2; test_plain: dòng 5-6; test_direct: dòng 9-10.
    "tests/test_db.py": "def test_query(client):\n    assert client\n\n\n"
                        "def test_plain():\n    assert True\n\n\n"
                        "def test_direct(db):\n    assert db == 0\n",
}

CONNECT = "app/db.py::connect"
ROOT_DB = "conftest.py::db"
ROOT_CLIENT = "conftest.py::client"
TEST_QUERY = "tests/test_db.py::test_query"


@pytest.fixture()
def scope(session: Session, tmp_path: Path, write_repo: RepoWriter) -> RepoScope:
    ensure_dev_account(session)
    ctx = dev_context(session)
    root = write_repo(tmp_path / "demo", FILES)
    repo = create_repo(session, ctx, "demo", str(root))
    opened = open_repo(session, ctx, repo.id)
    scan_repo(session, opened)
    session.commit()
    return opened


@pytest.fixture()
def client(engine: Engine, scope: RepoScope) -> Iterator[TestClient]:
    with TestClient(create_app(make_session_factory(engine))) as c:
        yield c


# ----- metadata lần quét -----

def test_scan_records_commit_and_pipeline_version(scope: RepoScope, client: TestClient) -> None:
    assert scope.repo.commit_sha == SHA
    assert scope.repo.pipeline_version == PIPELINE_VERSION
    body = client.get(f"/api/repos/{scope.repo_id}").json()
    assert body["commit_sha"] == SHA and body["pipeline_version"] == PIPELINE_VERSION
    # Thư mục .git không bị quét thành node.
    assert client.get(f"/api/repos/{scope.repo_id}/node",
                      params={"node": ".git"}).status_code == 404


# ----- test qua fixture -----

def test_tests_for_follows_fixtures(scope: RepoScope) -> None:
    """test_query -> fixture client -> fixture db (gốc) -> connect. Cạnh fixture là medium.
    test_direct dùng `db` của tests/conftest.py (không gọi connect) nên không liên quan."""
    result = linked_tests(scope, CONNECT)
    assert [(t.node.id, t.distance, t.confidence) for t in result.tests] == [
        (TEST_QUERY, 3, "medium")]
    assert linked_tests(scope, CONNECT, min_confidence="high").tests == []
    assert impact(scope, CONNECT).affected_tests_total == 1


# ----- architecture -----

def test_architecture(scope: RepoScope) -> None:
    result = architecture(scope)
    assert result.node_counts["file"] == 10
    assert result.edge_counts["INHERITS"] == 1 and result.edge_counts["USES_FIXTURE"] == 3
    assert result.tests_total == 3
    assert result.entries == {"pytest.fixture": 3}
    assert result.import_cycles == [["app/a.py", "app/b.py"]]
    assert result.import_cycles_total == 1
    # connect được gọi từ fixture db, từ main, và từ code cấp module của cli.py.
    top = result.hotspots[0]
    assert (top.node.id, top.fan_in, top.fan_out) == (CONNECT, 3, 0)
    assert [h.fan_in for h in result.hotspots] == sorted(
        (h.fan_in for h in result.hotspots), reverse=True)
    assert len(architecture(scope, limit=1).hotspots) == 1
    with pytest.raises(ValueError, match="limit"):
        architecture(scope, limit=0)


# ----- dead code -----

def test_dead_code_candidates(scope: RepoScope) -> None:
    result = dead_code(scope)
    assert [n.id for n in result.candidates] == [
        "app/b.py::fb2",  # không ai gọi
        "app/base.py::Base.run",
        "app/db.py::unused",
        "app/impl.py::Impl.extra",
    ]
    assert result.total == 4 and result.limitations == DEAD_CODE_LIMITATIONS
    ids = {n.id for n in result.candidates}
    assert "app/base.py::Base.name" not in ids  # property: dùng như thuộc tính
    assert "app/impl.py::Impl.step" not in ids  # ghi đè Base.step, có thể gọi qua lớp cha
    assert "app/cli.py::main" not in ids  # tên theo quy ước
    assert ROOT_DB not in ids and "tests/conftest.py::db" not in ids  # fixture
    assert "tests/test_db.py::test_plain" not in ids  # bài test do pytest gọi


def test_dead_code_counts_function_passed_as_value(session: Session, tmp_path: Path,
                                                   write_repo: RepoWriter) -> None:
    """Hàm chỉ được truyền như đối số (`Depends(dep)`) không phải ứng viên code chết."""
    ensure_dev_account(session)
    ctx = dev_context(session)
    root = write_repo(tmp_path / "refs", {
        "app.py": "def dep():\n    return 1\n\n\ndef orphan():\n    return 2\n\n\n"
                  "def wire(register):\n    register(dep)\n\n\nwire(print)\n"})
    repo = create_repo(session, ctx, "refs", str(root))
    opened = open_repo(session, ctx, repo.id)
    scan_repo(session, opened)
    assert [n.id for n in dead_code(opened).candidates] == ["app.py::orphan"]


def test_dead_code_excludes_alembic_migrations(session: Session, tmp_path: Path,
                                               write_repo: RepoWriter) -> None:
    """`upgrade`/`downgrade` trong migrations/versions là điểm vào Alembic, không phải code chết;
    `upgrade` ở file thường thì vẫn bị liệt kê."""
    ensure_dev_account(session)
    ctx = dev_context(session)
    migration = ('revision = "0001_x"\ndown_revision = None\n\n\n'
                 'def upgrade():\n    pass\n\n\ndef downgrade():\n    pass\n')
    root = write_repo(tmp_path / "mig", {
        "migrations/versions/0001_x.py": migration,
        "app/svc.py": "def upgrade():\n    return 1\n",  # cùng tên nhưng không phải migration
    })
    repo = create_repo(session, ctx, "mig", str(root))
    opened = open_repo(session, ctx, repo.id)
    scan_repo(session, opened)
    ids = {n.id for n in dead_code(opened).candidates}
    assert "migrations/versions/0001_x.py::upgrade" not in ids
    assert "migrations/versions/0001_x.py::downgrade" not in ids
    assert "app/svc.py::upgrade" in ids  # upgrade ngoài migration vẫn là ứng viên


def test_dead_code_skips_test_support_and_react_lifecycle(session: Session, tmp_path: Path,
                                                          write_repo: RepoWriter) -> None:
    """Hàm trong code hỗ trợ test (thư mục tests, e2e, conftest.py) không được xét. Method vòng
    đời React chỉ được loại trong file TS/JS; `render` của class Python vẫn là ứng viên."""
    ensure_dev_account(session)
    ctx = dev_context(session)
    root = write_repo(tmp_path / "support", {
        "app/svc.py": "def orphan():\n    return 1\n",
        "app/view.py": "class View:\n    def render(self):\n        return 1\n",
        "conftest.py": "def helper():\n    return 1\n",
        "tests/helpers.py": "def make_fake():\n    return 1\n",
        "web/e2e/harness.mjs": "class Page {\n  goto() {}\n}\n",
        "web/Boundary.tsx": "class Boundary {\n  render() { return null; }\n"
                            "  componentDidCatch() {}\n  extra() {}\n}\n",
    })
    repo = create_repo(session, ctx, "support", str(root))
    opened = open_repo(session, ctx, repo.id)
    scan_repo(session, opened)
    assert [n.id for n in dead_code(opened).candidates] == [
        "app/svc.py::orphan",
        "app/view.py::View.render",
        "web/Boundary.tsx::Boundary.extra",
    ]


# ----- changes -----

def test_changes_maps_lines_to_innermost_node(scope: RepoScope) -> None:
    result = changes(scope, [FileChange("app/db.py", ((2, 2),)), FileChange("nope.py")])
    assert [n.id for n in result.changed] == [CONNECT]
    assert result.unknown_files == ["nope.py"]
    assert [(i.node.id, i.distance) for i in result.affected] == [
        ("app/cli.py", 1), ("app/cli.py::main", 1), (ROOT_DB, 1), (ROOT_CLIENT, 2),
        (TEST_QUERY, 3)]
    assert [(i.node.id, i.distance) for i in result.affected_tests] == [(TEST_QUERY, 3)]
    assert result.affected_entries == {"pytest.fixture": 2}
    assert result.changed_tests == []

    # Method bị sửa: chỉ method, không kèm class chứa nó.
    method = changes(scope, [FileChange("app/impl.py", ((6, 6),))])
    assert [n.id for n in method.changed] == ["app/impl.py::Impl.step"]
    # Khoảng dòng phủ cả hai method.
    both = changes(scope, [FileChange("app/impl.py", ((6, 8),))])
    assert [n.id for n in both.changed] == ["app/impl.py::Impl.extra",
                                           "app/impl.py::Impl.step"]
    # Sửa dòng khai báo class (dòng 4, ngoài mọi method) cùng một method: class cũng bị sửa,
    # nhưng không kéo theo method `extra` không bị sửa.
    with_class = changes(scope, [FileChange("app/impl.py", ((4, 4), (6, 6)))])
    assert [n.id for n in with_class.changed] == ["app/impl.py::Impl",
                                                 "app/impl.py::Impl.step"]
    assert "app/impl.py::Impl.extra" not in {i.node.id for i in with_class.affected}
    # Một khoảng từ dòng khai báo vào tới thân method.
    spanning = changes(scope, [FileChange("app/impl.py", ((4, 6),))])
    assert [n.id for n in spanning.changed] == ["app/impl.py::Impl",
                                                "app/impl.py::Impl.step"]


def test_changes_module_level_and_whole_file(scope: RepoScope) -> None:
    # Dòng 3 nằm giữa hai hàm: code cấp module, gắn vào node file, không kéo theo hàm nào.
    between = changes(scope, [FileChange("app/db.py", ((3, 3),))])
    assert [n.id for n in between.changed] == ["app/db.py"]
    assert between.affected == []
    # Dòng 8 của cli.py là `X = connect()`, ngoài hàm main.
    module = changes(scope, [FileChange("app/cli.py", ((8, 8),))])
    assert [n.id for n in module.changed] == ["app/cli.py"]

    whole = changes(scope, [FileChange("app/db.py")])
    assert [n.id for n in whole.changed] == ["app/db.py"]
    assert [i.node.id for i in whole.affected_tests] == [TEST_QUERY]

    tests = changes(scope, [FileChange("tests/test_db.py", ((6, 6),))])
    assert [n.id for n in tests.changed_tests] == ["tests/test_db.py::test_plain"]


def test_changes_rejects_bad_ranges(scope: RepoScope) -> None:
    for bad in ((0, 1), (5, 2)):
        with pytest.raises(ValueError, match="khoảng dòng"):
            changes(scope, [FileChange("app/db.py", (bad,))])


# ----- API -----

def test_api_architecture_and_graph_inherits(client: TestClient, scope: RepoScope) -> None:
    base = f"/api/repos/{scope.repo_id}"
    body = client.get(f"{base}/architecture").json()
    assert body["import_cycles"] == [["app/a.py", "app/b.py"]]
    assert body["hotspots"][0]["node"]["id"] == CONNECT
    assert client.get(f"{base}/architecture", params={"limit": 0}).status_code == 422

    impl = "app/impl.py::Impl"
    plain = client.get(f"{base}/graph", params={"node": impl}).json()
    assert not any(e["kind"] == "INHERITS" for e in plain["edges"])
    with_bases = client.get(f"{base}/graph", params={"node": impl, "inherits": True}).json()
    assert [(e["source"], e["target"]) for e in with_bases["edges"]
            if e["kind"] == "INHERITS"] == [(impl, "app/base.py::Base")]


def test_api_dead_code(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/dead-code"
    body = client.get(url).json()
    assert body["total"] == 4 and not body["truncated"]
    assert body["limitations"] == list(DEAD_CODE_LIMITATIONS)
    cut = client.get(url, params={"limit": 1}).json()
    assert cut["total"] == 4 and cut["truncated"]
    assert [n["id"] for n in cut["candidates"]] == ["app/b.py::fb2"]


def test_api_changes(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/changes"
    body = client.post(url, json={"files": [{"path": "app/db.py", "lines": [[1, 2]]},
                                            {"path": "nope.py"}], "limit": 2}).json()
    assert [n["id"] for n in body["changed"]] == [CONNECT]
    assert body["unknown_files"] == ["nope.py"]
    assert body["affected_total"] == 5 and len(body["affected"]) == 2 and body["truncated"]
    assert body["affected_tests_total"] == 1
    assert body["affected_tests"][0]["node"]["id"] == TEST_QUERY
    assert client.post(url, json={"files": []}).status_code == 422
    assert client.post(url, json={"files": [{"path": "a.py", "lines": [[1]]}]}).status_code == 422
    bad = client.post(url, json={"files": [{"path": "app/db.py", "lines": [[5, 2]]}]})
    assert bad.status_code == 400 and "khoảng dòng" in bad.json()["detail"]
