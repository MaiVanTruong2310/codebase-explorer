"""Admin và thành viên của tenant này không thấy hay sửa được user, lời mời, phiên, repo và
quyền repo của tenant khác. Mọi trường hợp trả 404, giống như đối tượng không tồn tại."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.core.config import get_settings
from explorer.store.db import make_session_factory
from explorer.store.models import Tenant

RepoWriter = Callable[[Path, dict[str, str]], Path]
PASSWORD = "mat-khau-du-dai-1"


@pytest.fixture()
def clients(engine: Engine, session: Session,
            monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], TestClient]]:
    monkeypatch.setattr(get_settings(), "dev_auth_fallback", False)
    app = create_app(make_session_factory(engine))
    made: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app, follow_redirects=False)
        c.__enter__()
        made.append(c)
        return c

    yield make
    for c in made:
        c.__exit__(None, None, None)


def _register(c: TestClient, email: str, company: str) -> dict[str, Any]:
    res = c.post("/api/auth/register", json={"company_name": company, "name": "Admin",
                                             "email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    # Starter chỉ có 1 seat: chuyển sang Teams để mời được thành viên. Ghi thẳng DB vì nâng
    # gói qua API cần Operator duyệt (billing/plan_requests.py).
    tenant_id = uuid.UUID(c.get("/api/me").json()["tenant_id"])
    with c.app.state.session_factory() as db:  # type: ignore[attr-defined]
        tenant = db.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.plan = "teams"
        db.commit()
    return body


def test_admin_cannot_touch_other_tenant(clients: Callable[[], TestClient], tmp_path: Path,
                                         write_repo: RepoWriter) -> None:
    a, b = clients(), clients()
    _register(a, "admin@a.vn", "Công ty A")
    admin_b = _register(b, "admin@b.vn", "Công ty B")
    assert a.get("/api/me").json()["tenant_id"] != admin_b["tenant_id"]

    invite_b = b.post("/api/admin/invites", json={"email": "dev@b.vn"}).json()
    root = write_repo(tmp_path / "b-repo", {"x.py": "def g():\n    pass\n"})
    repo_b = b.post("/api/repos", json={"path": str(root)}).json()

    assert [u["email"] for u in a.get("/api/admin/users").json()] == ["admin@a.vn"]
    assert a.get("/api/admin/invites").json() == []
    assert a.get("/api/repos").json() == []

    assert a.patch(f"/api/admin/users/{admin_b['id']}",
                   json={"is_active": False}).status_code == 404
    assert a.delete(f"/api/admin/invites/{invite_b['id']}").status_code == 404
    assert a.get(f"/api/repos/{repo_b['id']}").status_code == 404
    assert a.patch(f"/api/repos/{repo_b['id']}",
                   json={"access_mode": "manual"}).status_code == 404
    assert a.get(f"/api/repos/{repo_b['id']}/access").status_code == 404

    # Repo của A không cấp quyền được cho user của B.
    root_a = write_repo(tmp_path / "a-repo", {"y.py": "def h():\n    pass\n"})
    repo_a = a.post("/api/repos", json={"path": str(root_a)}).json()
    assert a.put(f"/api/repos/{repo_a['id']}/access/{admin_b['id']}",
                 json={"role": "viewer"}).status_code == 404

    # Mọi thứ của B vẫn nguyên.
    assert b.get("/api/me").status_code == 200
    assert [i["status"] for i in b.get("/api/admin/invites").json()] == ["pending"]
    assert b.get(f"/api/repos/{repo_b['id']}").json()["access_mode"] == "tenant"


def test_sessions_are_per_user(clients: Callable[[], TestClient]) -> None:
    a, b = clients(), clients()
    _register(a, "admin@a.vn", "Công ty A")
    _register(b, "admin@b.vn", "Công ty B")
    b_session = b.get("/api/me/sessions").json()[0]["id"]
    assert all(s["id"] != b_session for s in a.get("/api/me/sessions").json())
    assert a.delete(f"/api/me/sessions/{b_session}").status_code == 404
    assert b.get("/api/me").status_code == 200


def test_invite_token_only_joins_its_tenant(clients: Callable[[], TestClient]) -> None:
    a, b = clients(), clients()
    _register(a, "admin@a.vn", "Công ty A")
    _register(b, "admin@b.vn", "Công ty B")
    link = a.post("/api/admin/invites", json={"email": "dev@x.vn"}).json()["link"]
    member = clients()
    me = member.post(f"/api/invites/{link.rsplit('/', 1)[1]}/accept",
                     json={"password": PASSWORD}).json()
    assert me["tenant_id"] == a.get("/api/me").json()["tenant_id"]
    assert [u["email"] for u in b.get("/api/admin/users").json()] == ["admin@b.vn"]
