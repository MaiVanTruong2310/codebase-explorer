"""Quyền theo gói qua API (Postgres thật, tài khoản test)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_auth_api import force_plan

from explorer.api.main import create_app
from explorer.store.db import make_session_factory
from explorer.store.models import Tenant
from explorer.store.seed import ensure_dev_account

RepoWriter = Callable[[Path, dict[str, str]], Path]

FILES = {
    "app/__init__.py": "",
    "app/util.py": "def helper():\n    return 1\n",
    "app/service.py": "from .util import helper\n\n\ndef handle():\n    return helper()\n",
}
HELPER = "app/util.py::helper"


@pytest.fixture()
def client(engine: Engine, session: Session) -> Iterator[TestClient]:
    ensure_dev_account(session)
    session.commit()
    with TestClient(create_app(make_session_factory(engine))) as c:
        yield c


@pytest.fixture()
def repo_id(client: TestClient, tmp_path: Path, write_repo: RepoWriter) -> str:
    res = client.post("/api/repos", json={"path": str(write_repo(tmp_path / "demo", FILES))})
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def _set_plan(client: TestClient, plan: str) -> dict[str, object]:
    res = client.put("/api/tenant/plan", json={"plan": plan})
    assert res.status_code == 200, res.text
    body: dict[str, object] = res.json()
    return body


def test_dev_workspace_is_pro_and_new_tenant_defaults_to_starter(
        client: TestClient, session: Session) -> None:
    plan = client.get("/api/tenant/plan").json()
    assert plan["plan"] == "pro" and plan["max_repos"] == 10 and plan["repo_count"] == 0
    other = Tenant(slug="new-co", name="Khách mới")
    session.add(other)
    session.commit()
    assert other.plan == "starter"


def test_unknown_plan_is_rejected(client: TestClient) -> None:
    assert client.put("/api/tenant/plan", json={"plan": "gold"}).status_code == 422


def test_starter_blocks_advanced_features(client: TestClient, repo_id: str) -> None:
    _set_plan(client, "starter")
    base = f"/api/repos/{repo_id}"
    blocked = [
        client.get(f"{base}/impact", params={"node": HELPER}),
        client.get(f"{base}/tests-for", params={"node": HELPER}),
        client.get(f"{base}/trace", params={"source": "app/service.py::handle",
                                            "target": HELPER}),
        client.get(f"{base}/architecture"),
        client.get(f"{base}/dead-code"),
        client.post(f"{base}/changes",
                    json={"files": [{"path": "app/util.py", "lines": [[1, 2]]}]}),
    ]
    for res in blocked:
        assert res.status_code == 403, res.text
        body = res.json()
        assert body["code"] == "plan_limit" and body["plan"] == "starter"

    # Call graph, code và file lân cận vẫn dùng được, trong giới hạn độ sâu.
    assert client.get(f"{base}/graph", params={"node": HELPER, "depth": 3}).status_code == 200
    deep = client.get(f"{base}/graph", params={"node": HELPER, "depth": 4})
    assert deep.status_code == 403 and "độ sâu 3" in deep.json()["detail"]
    assert client.get(f"{base}/code", params={"node": HELPER}).status_code == 200
    assert client.get(f"{base}/file-neighbors",
                      params={"node": "app/util.py"}).status_code == 200

    # Owner không tự nâng gói được: phải qua yêu cầu thanh toán và Operator duyệt.
    up = client.put("/api/tenant/plan", json={"plan": "pro"})
    assert up.status_code == 402, up.text
    assert client.get("/api/tenant/plan").json()["plan"] == "starter"
    # Gói đã lên (Operator duyệt, xem test_plan_requests_api.py) thì dùng được ngay.
    force_plan(client, "pro")
    assert client.get(f"{base}/impact", params={"node": HELPER}).status_code == 200


def test_starter_repo_and_file_limits(client: TestClient, repo_id: str, tmp_path: Path,
                                      write_repo: RepoWriter) -> None:
    plan = _set_plan(client, "starter")
    assert plan["repo_count"] == 1 and plan["max_repos"] == 1
    second = write_repo(tmp_path / "second", FILES)
    res = client.post("/api/repos", json={"path": str(second)})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"

    # Repo có hơn 500 file: quét lại theo Starter thì lỗi, đồ thị cũ vẫn giữ.
    for i in range(501):
        (tmp_path / "demo" / "app" / f"m{i}.py").write_text("", encoding="utf-8")
    assert client.post(f"/api/repos/{repo_id}/scan").status_code == 422
    graph = client.get(f"/api/repos/{repo_id}/graph", params={"node": HELPER})
    assert graph.status_code == 200
