"""API trên Postgres thật, chạy dưới tài khoản test."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.analysis.discover import RepoTooLargeError
from explorer.api.main import create_app
from explorer.store.db import make_session_factory
from explorer.store.seed import ensure_dev_account
from explorer.worker import scan_orchestrator

RepoWriter = Callable[[Path, dict[str, str]], Path]

FILES = {
    "app/__init__.py": "",
    "app/util.py": "def helper():\n    return 1\n",
    "app/service.py": "from .util import helper\n\n\ndef handle():\n    return helper()\n",
}


@pytest.fixture()
def client(engine: Engine, session: Session) -> Iterator[TestClient]:
    ensure_dev_account(session)
    session.commit()
    with TestClient(create_app(make_session_factory(engine))) as c:
        yield c


@pytest.fixture()
def repo_id(client: TestClient, tmp_path: Path, write_repo: RepoWriter) -> str:
    root = write_repo(tmp_path / "demo", FILES)
    res = client.post("/api/repos", json={"path": str(root)})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "ready" and body["name"] == "demo"
    return str(body["id"])


def test_health_and_me(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    me = client.get("/api/me").json()
    assert me["email"] == "test@codebase-explorer.local" and me["auth"] == "test-account"


def test_repo_list_tree_and_errors(client: TestClient, repo_id: str, tmp_path: Path) -> None:
    assert [r["id"] for r in client.get("/api/repos").json()] == [repo_id]
    top = client.get(f"/api/repos/{repo_id}/tree").json()
    assert [(n["id"], n["has_children"]) for n in top] == [("app", True)]
    files = client.get(f"/api/repos/{repo_id}/tree", params={"parent": "app"}).json()
    assert [n["id"] for n in files] == ["app/__init__.py", "app/service.py", "app/util.py"]

    assert client.post("/api/repos", json={"path": str(tmp_path / "demo")}).status_code == 409
    assert client.post("/api/repos", json={"path": str(tmp_path / "nope")}).status_code == 400
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/repos/{missing}").status_code == 404
    assert client.get(f"/api/repos/{repo_id}/node", params={"node": "x.py"}).status_code == 404


def test_graph_impact_code(client: TestClient, repo_id: str) -> None:
    helper = "app/util.py::helper"
    g = client.get(f"/api/repos/{repo_id}/graph", params={"node": helper}).json()
    assert {n["id"] for n in g["nodes"]} == {helper, "app/service.py::handle"}
    assert g["edges"][0]["confidence"] == "high" and g["edges"][0]["lines"] == [5]

    with_imports = client.get(f"/api/repos/{repo_id}/graph",
                              params={"node": "app/service.py", "imports": True}).json()
    assert any(e["kind"] == "IMPORTS" for e in with_imports["edges"])

    imp = client.get(f"/api/repos/{repo_id}/impact", params={"node": helper}).json()
    assert imp["affected_total"] == 1 and not imp["truncated"]
    assert imp["affected"][0]["node"]["id"] == "app/service.py::handle"

    code = client.get(f"/api/repos/{repo_id}/code", params={"node": helper}).json()
    assert code["text"] == "def helper():\n    return 1" and code["start_line"] == 1
    whole = client.get(f"/api/repos/{repo_id}/code", params={"node": "app/service.py"}).json()
    assert whole["end_line"] == 5
    assert client.get(f"/api/repos/{repo_id}/code", params={"node": "app"}).status_code == 400
    folder = client.get(f"/api/repos/{repo_id}/graph", params={"node": "app", "depth": 5})
    assert folder.status_code == 400 and "chọn file" in folder.json()["detail"]


def test_search(client: TestClient, repo_id: str) -> None:
    url = f"/api/repos/{repo_id}/search"
    found = client.get(url, params={"q": "HELP"}).json()
    assert [n["id"] for n in found] == ["app/util.py::helper"]
    # Tên bắt đầu bằng chuỗi tìm (util.py) đứng trước node chỉ khớp theo đường dẫn (helper).
    by_path = [n["id"] for n in client.get(url, params={"q": "util"}).json()]
    assert by_path == ["app/util.py", "app/util.py::helper"]
    # Ký tự đặc biệt của LIKE được coi là chữ thường.
    assert client.get(url, params={"q": "%"}).json() == []
    assert client.get(url, params={"q": ""}).status_code == 422


def test_query_validation(client: TestClient, repo_id: str) -> None:
    base = f"/api/repos/{repo_id}/impact"
    node = "app/util.py::helper"
    assert client.get(base, params={"node": node, "depth": 0}).status_code == 422
    assert client.get(base, params={"node": node, "depth": 11}).status_code == 422
    assert client.get(base, params={"node": node, "min_confidence": "sure"}).status_code == 422
    assert client.get(base).status_code == 422


def _fail_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    def too_large(*_args: object, **_kwargs: object) -> None:
        raise RepoTooLargeError("repo có hơn 1 file .py")
    monkeypatch.setattr(scan_orchestrator, "analyze", too_large)


def test_failed_first_scan_leaves_no_repo(client: TestClient, tmp_path: Path,
                                          write_repo: RepoWriter,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_repo(tmp_path / "demo", FILES)
    _fail_scan(monkeypatch)
    res = client.post("/api/repos", json={"path": str(root)})
    assert res.status_code == 422 and "hơn 1 file" in res.json()["detail"]
    assert client.get("/api/repos").json() == []
    # Sửa xong thì thêm lại được với cùng tên (trước đây bị 409).
    monkeypatch.undo()
    again = client.post("/api/repos", json={"path": str(root)})
    assert again.status_code == 201 and again.json()["status"] == "ready"


def test_failed_rescan_keeps_previous_graph(client: TestClient, repo_id: str,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    before = client.get(f"/api/repos/{repo_id}").json()
    _fail_scan(monkeypatch)
    assert client.post(f"/api/repos/{repo_id}/scan").status_code == 422
    after = client.get(f"/api/repos/{repo_id}").json()
    assert after["status"] == "failed" and "hơn 1 file" in after["error"]
    # Đồ thị, stats và thời điểm quét thành công gần nhất vẫn là của lần trước.
    assert after["scanned_at"] == before["scanned_at"] and after["stats"] == before["stats"]
    assert [n["id"] for n in client.get(f"/api/repos/{repo_id}/tree").json()] == ["app"]


def test_decorators_in_node_and_code(client: TestClient, tmp_path: Path,
                                     write_repo: RepoWriter) -> None:
    root = write_repo(tmp_path / "mcp", {"server.py": (
        "@mcp.tool()\ndef get_weather(city):\n    return city\n\n\n"
        "@staticmethod\ndef plain():\n    pass\n")})
    repo = client.post("/api/repos", json={"path": str(root)}).json()["id"]
    node = client.get(f"/api/repos/{repo}/node", params={"node": "server.py::get_weather"}).json()
    assert node["decorators"] == ["mcp.tool"] and node["entry_decorator"] == "mcp.tool"
    assert (node["line"], node["end_line"]) == (1, 3)
    code = client.get(f"/api/repos/{repo}/code", params={"node": "server.py::get_weather"}).json()
    assert code["text"].startswith("@mcp.tool()\ndef get_weather")
    plain = client.get(f"/api/repos/{repo}/node", params={"node": "server.py::plain"}).json()
    assert plain["decorators"] == ["staticmethod"] and plain["entry_decorator"] is None
    file_node = client.get(f"/api/repos/{repo}/node", params={"node": "server.py"}).json()
    assert file_node["decorators"] == [] and file_node["entry_decorator"] is None


def test_mcp_tool_links_client_and_handler(client: TestClient, tmp_path: Path,
                                           write_repo: RepoWriter) -> None:
    root = write_repo(tmp_path / "mcp2", {
        "server.py": "@mcp.tool()\ndef get_weather(city):\n    return city\n",
        "client.py": ("async def main(session):\n"
                      "    await session.call_tool('get_weather', {'city': 'Hanoi'})\n")})
    repo = client.post("/api/repos", json={"path": str(root)}).json()["id"]
    handler, tool, caller = "server.py::get_weather", "mcp:tool:get_weather", "client.py::main"
    # Sửa hàm xử lý thì client gọi tool bị ảnh hưởng (đi qua node tool).
    imp = client.get(f"/api/repos/{repo}/impact", params={"node": handler}).json()
    assert [(i["node"]["id"], i["distance"]) for i in imp["affected"]] == [(tool, 1), (caller, 2)]
    g = client.get(f"/api/repos/{repo}/graph", params={"node": tool}).json()
    assert {(e["source"], e["target"], e["kind"]) for e in g["edges"]} == {
        (caller, tool, "MCP_CALLS"), (tool, handler, "DISPATCHES")}
    assert g["center"]["kind"] == "mcp"
    assert client.get(f"/api/repos/{repo}/code", params={"node": tool}).status_code == 400
    # Node ảo không nằm trong cây thư mục.
    assert tool not in [n["id"] for n in client.get(f"/api/repos/{repo}/tree").json()]


def test_rescan(client: TestClient, repo_id: str, tmp_path: Path) -> None:
    (tmp_path / "demo" / "app" / "util.py").write_text(
        "def helper():\n    return 1\n\n\ndef extra():\n    pass\n", encoding="utf-8")
    res = client.post(f"/api/repos/{repo_id}/scan")
    assert res.status_code == 200 and res.json()["stats"]["nodes"]["function"] == 3
