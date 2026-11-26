"""Truy vấn file_neighbors, tests_for, impact mở rộng và trace trên Postgres thật.

Giá trị mong đợi suy ra từ mã nguồn của repo mẫu (FILES bên dưới), không chép từ
kết quả chạy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.core.errors import InvalidQueryError, NotFoundError
from explorer.store.db import make_session_factory
from explorer.store.queries import (
    TEST_LIMITATIONS,
    FileNeighbor,
    file_neighbors,
    impact,
    trace,
)
from explorer.store.queries import tests_for as linked_tests
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import RepoScope, create_repo, dev_context, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]

FILES = {
    # Re-export: `from app import compute` tạo IMPORTS tới app/__init__.py, còn lời gọi
    # trỏ tới app/core.py.
    "app/__init__.py": "from .core import compute\n",
    "app/core.py": '''
def compute():
    return leaf()


def leaf():
    return 1


class Svc:
    def run(self):
        return compute()
''',
    "app/api.py": '''
from fastapi import APIRouter

from app import compute

router = APIRouter()


@router.get("/x")
def endpoint():
    return compute()
''',
    # MCP: client gọi theo tên, server đăng ký bằng decorator.
    "app/server.py": '''
from mcp.server.fastmcp import FastMCP

from .core import leaf

mcp = FastMCP("demo")


@mcp.tool()
def weather():
    return leaf()
''',
    "app/client.py": '''
async def ask(session):
    return await session.call_tool("weather")
''',
    # Lời gọi ambiguous: hai ứng viên, mỗi ứng viên một cạnh low.
    "app/a.py": "class A:\n    def save(self):\n        pass\n",
    "app/b.py": "class B:\n    def save(self):\n        pass\n",
    "app/guess.py": "def store(obj):\n    obj.save()\n",
    "tests/test_core.py": '''
from app.core import Svc, compute


def run_compute():
    return compute()


def test_compute():
    assert compute() == 1


def test_via_helper():
    assert run_compute() == 1


class TestSvc:
    def test_run(self):
        assert Svc().run() == 1


class Other:
    def test_not_collected(self):
        compute()
''',
    # Repo mẫu nằm trong fixtures: không phải test của repo này.
    "tests/fixtures/sample/test_fake.py": '''
from app.core import compute


def test_fake():
    compute()
''',
}

CORE = "app/core.py"
COMPUTE = "app/core.py::compute"
LEAF = "app/core.py::leaf"
T = "tests/test_core.py"
TEST_COMPUTE = f"{T}::test_compute"
TEST_HELPER = f"{T}::test_via_helper"
TEST_RUN = f"{T}::TestSvc.test_run"
NOT_COLLECTED = f"{T}::Other.test_not_collected"
ASK = "app/client.py::ask"
WEATHER = "app/server.py::weather"
MCP_TOOL = "mcp:tool:weather"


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


def _rows(rows: list[FileNeighbor]) -> list[tuple[str, bool, int, int, bool]]:
    return [(n.file.id, n.imports, n.edge_count, n.call_site_count, n.via_mcp) for n in rows]


# ----- file_neighbors -----

def test_file_neighbors_follows_calls_through_reexport(scope: RepoScope) -> None:
    """`from app import compute`: IMPORTS trỏ tới __init__.py, lời gọi trỏ tới core.py."""
    result = file_neighbors(scope, "app/api.py")
    assert _rows(result.outgoing) == [
        ("app/__init__.py", True, 0, 0, False),
        (CORE, False, 1, 1, False),
    ]
    assert result.incoming == []


def test_file_neighbors_incoming(scope: RepoScope) -> None:
    result = file_neighbors(scope, CORE)
    assert result.outgoing == []
    assert _rows(result.incoming) == [
        ("app/__init__.py", True, 0, 0, False),
        ("app/api.py", False, 1, 1, False),
        ("app/server.py", True, 1, 1, False),
        ("tests/fixtures/sample/test_fake.py", True, 1, 1, False),
        # test_compute, run_compute, Other.test_not_collected -> compute; test_run -> Svc và
        # Svc.run: 5 cạnh, mỗi cạnh một dòng gọi.
        (T, True, 5, 5, False),
    ]
    # Ở ngưỡng high, cạnh medium test_run -> Svc.run bị loại.
    high = {n.file.id: n.edge_count for n in file_neighbors(scope, CORE, "high").incoming}
    assert high[T] == 4


def test_file_neighbors_through_mcp_node(scope: RepoScope) -> None:
    assert _rows(file_neighbors(scope, "app/client.py").outgoing) == [
        ("app/server.py", False, 1, 1, True)]
    server = file_neighbors(scope, "app/server.py")
    assert _rows(server.incoming) == [("app/client.py", False, 1, 1, True)]
    assert _rows(server.outgoing) == [(CORE, True, 1, 1, False)]
    # Cạnh MCP_CALLS có mức medium: ở ngưỡng high không còn đường qua MCP.
    assert file_neighbors(scope, "app/client.py", "high").outgoing == []


def test_file_neighbors_drops_low_confidence_calls(scope: RepoScope) -> None:
    assert file_neighbors(scope, "app/guess.py").outgoing == []
    assert _rows(file_neighbors(scope, "app/guess.py", "low").outgoing) == [
        ("app/a.py", False, 1, 1, False), ("app/b.py", False, 1, 1, False)]


def test_file_neighbors_rejects_non_file(scope: RepoScope) -> None:
    for node_id in ("app", COMPUTE, "app/core.py::Svc", "app/core.py::Svc.run", MCP_TOOL):
        with pytest.raises(InvalidQueryError):
            file_neighbors(scope, node_id)
    with pytest.raises(NotFoundError):
        file_neighbors(scope, "app/missing.py")


# ----- tests_for -----

def test_tests_for_function(scope: RepoScope) -> None:
    result = linked_tests(scope, COMPUTE)
    assert [(t.node.id, t.distance, t.confidence) for t in result.tests] == [
        (TEST_COMPUTE, 1, "high"),
        (TEST_HELPER, 2, "high"),  # qua hàm phụ trợ run_compute
        (TEST_RUN, 2, "medium"),  # qua Svc.run, cạnh suy kiểu
    ]
    assert result.total == 3 and result.limitations == TEST_LIMITATIONS
    ids = {t.node.id for t in result.tests}
    # Hàm phụ trợ, method của class không phải Test*, và file trong fixtures không phải test.
    assert f"{T}::run_compute" not in ids
    assert NOT_COLLECTED not in ids
    assert "tests/fixtures/sample/test_fake.py::test_fake" not in ids


def test_tests_for_confidence_and_depth(scope: RepoScope) -> None:
    high = linked_tests(scope, COMPUTE, min_confidence="high")
    assert [t.node.id for t in high.tests] == [TEST_COMPUTE, TEST_HELPER]
    near = linked_tests(scope, COMPUTE, depth=1)
    assert [t.node.id for t in near.tests] == [TEST_COMPUTE]


def test_tests_for_container_uses_members(scope: RepoScope) -> None:
    """File: tính từ mọi node bên trong. test_run gọi thẳng class Svc (cạnh high, 1 bước)."""
    result = linked_tests(scope, CORE)
    assert [(t.node.id, t.distance, t.confidence) for t in result.tests] == [
        (TEST_RUN, 1, "high"), (TEST_COMPUTE, 1, "high"), (TEST_HELPER, 2, "high")]
    # Thư mục cũng được, giống impact; test nằm trong chính thư mục đó không tính.
    assert linked_tests(scope, "tests").tests == []
    assert linked_tests(scope, "app").total == 3


# ----- impact mở rộng -----

def test_impact_counts_tests_and_entries(scope: RepoScope) -> None:
    result = impact(scope, COMPUTE)
    assert len(result.affected) == 8
    assert result.affected_tests_total == 3
    assert result.affected_entries == {"router.get": 1}
    flagged = {i.node.id for i in result.affected if i.node.is_test}
    assert flagged == {TEST_COMPUTE, TEST_HELPER, TEST_RUN}

    # Sửa leaf ảnh hưởng tới tool MCP `weather` và, qua compute, tới route.
    assert impact(scope, LEAF).affected_entries == {"mcp.tool": 1, "router.get": 1}


@pytest.mark.parametrize("node_id", [COMPUTE, LEAF, CORE, "app", "app/core.py::Svc", T])
@pytest.mark.parametrize("min_confidence", ["high", "medium", "low"])
@pytest.mark.parametrize("depth", [1, 2, 5])
def test_impact_test_count_matches_tests_for(scope: RepoScope, node_id: str,
                                             min_confidence: str, depth: int) -> None:
    assert (impact(scope, node_id, depth, min_confidence).affected_tests_total
            == linked_tests(scope, node_id, depth, min_confidence).total)


# ----- trace -----

def test_trace_single_path(scope: RepoScope) -> None:
    result = trace(scope, TEST_COMPUTE, LEAF)
    assert result.distance == 2 and not result.truncated
    assert result.paths == [[TEST_COMPUTE, COMPUTE, LEAF]]
    assert [n.id for n in result.nodes] == [COMPUTE, LEAF, TEST_COMPUTE]
    assert [(e.source, e.target) for e in result.edges] == [
        (COMPUTE, LEAF), (TEST_COMPUTE, COMPUTE)]


def test_trace_from_file_and_k_paths(scope: RepoScope) -> None:
    """Từ file test: ba hàm gọi thẳng compute nên có ba đường dài 2. Đường qua Svc.run dài 3
    không được trả về."""
    full = trace(scope, T, LEAF)
    assert full.distance == 2 and not full.truncated
    assert full.paths == [[NOT_COLLECTED, COMPUTE, LEAF], [f"{T}::run_compute", COMPUTE, LEAF],
                          [TEST_COMPUTE, COMPUTE, LEAF]]

    one = trace(scope, T, LEAF, k_paths=1)
    assert one.truncated and one.paths == [[NOT_COLLECTED, COMPUTE, LEAF]]
    assert {n.id for n in one.nodes} == {NOT_COLLECTED, COMPUTE, LEAF}
    assert len(one.edges) == 2
    assert not trace(scope, T, LEAF, k_paths=3).truncated


def test_trace_through_mcp_node(scope: RepoScope) -> None:
    result = trace(scope, ASK, LEAF)
    assert result.distance == 3
    assert result.paths == [[ASK, MCP_TOOL, WEATHER, LEAF]]
    assert {e.kind for e in result.edges} == {"MCP_CALLS", "DISPATCHES", "CALLS"}
    # MCP_CALLS là medium: ở ngưỡng high không có đường.
    assert trace(scope, ASK, LEAF, min_confidence="high").distance is None


def test_trace_no_path(scope: RepoScope) -> None:
    for result in (trace(scope, LEAF, TEST_COMPUTE), trace(scope, TEST_COMPUTE, LEAF, depth=1)):
        assert result.distance is None and not result.truncated
        assert result.paths == [] and result.nodes == [] and result.edges == []


def test_trace_rejects_directory_and_overlap(scope: RepoScope) -> None:
    for source, target in (("app", LEAF), (LEAF, "tests"), (LEAF, LEAF), (CORE, LEAF),
                           (LEAF, CORE)):
        with pytest.raises(InvalidQueryError):
            trace(scope, source, target)
    with pytest.raises(NotFoundError):
        trace(scope, "nope.py", LEAF)
    with pytest.raises(NotFoundError):
        trace(scope, LEAF, "nope.py")


# ----- API -----

def test_api_file_neighbors(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/file-neighbors"
    body = client.get(url, params={"node": "app/client.py"}).json()
    assert body["file"]["id"] == "app/client.py" and body["min_confidence"] == "medium"
    assert body["incoming"] == []
    assert [(n["file"]["id"], n["via_mcp"]) for n in body["outgoing"]] == [
        ("app/server.py", True)]
    assert client.get(url, params={"node": COMPUTE}).status_code == 400
    assert client.get(url, params={"node": "app"}).status_code == 400
    assert client.get(url, params={"node": "nope.py"}).status_code == 404
    assert client.get(url, params={"node": CORE, "min_confidence": "x"}).status_code == 422


def test_api_tests_for(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/tests-for"
    body = client.get(url, params={"node": COMPUTE}).json()
    assert body["total"] == 3 and not body["truncated"]
    assert [t["node"]["id"] for t in body["tests"]] == [TEST_COMPUTE, TEST_HELPER, TEST_RUN]
    assert body["tests"][0]["node"]["is_test"] is True
    assert body["limitations"] == list(TEST_LIMITATIONS)

    cut = client.get(url, params={"node": COMPUTE, "limit": 1}).json()
    assert cut["total"] == 3 and cut["truncated"] and len(cut["tests"]) == 1
    assert client.get(url, params={"node": "nope.py"}).status_code == 404
    assert client.get(url, params={"node": COMPUTE, "depth": 99}).status_code == 422


def test_api_impact_has_test_and_entry_counts(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/impact"
    body = client.get(url, params={"node": COMPUTE, "limit": 1}).json()
    # Hai số đếm tính trên toàn bộ vùng ảnh hưởng, không phụ thuộc `limit`.
    assert body["truncated"] and len(body["affected"]) == 1
    assert body["affected_total"] == 8 and body["affected_tests_total"] == 3
    assert body["affected_entries"] == {"router.get": 1}
    node = client.get(f"/api/repos/{scope.repo_id}/node", params={"node": LEAF}).json()
    assert node["is_test"] is False


def test_api_trace(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/trace"
    body = client.get(url, params={"source": ASK, "target": LEAF}).json()
    assert body["distance"] == 3 and body["paths"] == [[ASK, MCP_TOOL, WEATHER, LEAF]]
    assert body["source"]["id"] == ASK and body["target"]["id"] == LEAF

    none = client.get(url, params={"source": LEAF, "target": ASK}).json()
    assert none["distance"] is None and none["paths"] == []

    folder = client.get(url, params={"source": "app", "target": LEAF})
    assert folder.status_code == 400 and "thư mục" in folder.json()["detail"]
    overlap = client.get(url, params={"source": CORE, "target": LEAF})
    assert overlap.status_code == 400 and "chứa nhau" in overlap.json()["detail"]
    assert client.get(url, params={"source": "nope.py", "target": LEAF}).status_code == 404
    assert client.get(url, params={"source": ASK, "target": LEAF,
                                   "k_paths": 99}).status_code == 422
