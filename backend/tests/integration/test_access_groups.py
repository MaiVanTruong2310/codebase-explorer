"""Quyền repo chặt cho Enterprise: repo mới mặc định manual, nhóm thành viên, ma trận quyền,
khoá chặt mọi repo, xuất nhật ký (api/routers/admin_access.py, auth/rbac.py)."""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import invite_and_accept, register
from test_enterprise_company import _activate, _company
from test_seats_roles import RepoWriter, _age_scan

from explorer.api.routers.admin_access import _csv_safe
from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import MemberGroupMember

Factory = Callable[[], TestClient]
KEY = "khoa-operator-dung-cho-test-1234567890"


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _add_repo(admin: TestClient, root: Path, write_repo: RepoWriter, name: str) -> str:
    path = write_repo(root / name, {"a.py": "def f():\n    pass\n"})
    res = admin.post("/api/repos", json={"path": str(path)})
    assert res.status_code == 201, res.text
    rid: str = res.json()["id"]
    return rid


def _setup(app_factory: Factory, tmp_path: Path, write_repo: RepoWriter) -> dict[str, Any]:
    """Công ty Enterprise có owner, hai developer và hai repo (mặc định manual)."""
    owner = _activate(app_factory, _company(app_factory()))
    dev1, dev2 = app_factory(), app_factory()
    me1 = invite_and_accept(owner, dev1, "dev1@acme.vn")
    me2 = invite_and_accept(owner, dev2, "dev2@acme.vn")
    return {
        "owner": owner, "dev1": dev1, "dev2": dev2, "id1": me1["id"], "id2": me2["id"],
        "repo1": _add_repo(owner, tmp_path, write_repo, "proj1"),
        "repo2": _add_repo(owner, tmp_path, write_repo, "proj2")}


def test_groups_grant_repo_access(app_factory: Factory, no_fallback: None, ops: None,
                                  tmp_path: Path, write_repo: RepoWriter,
                                  session: Session) -> None:
    s = _setup(app_factory, tmp_path, write_repo)
    owner, dev1, dev2 = s["owner"], s["dev1"], s["dev2"]
    assert owner.get(f"/api/repos/{s['repo1']}").json()["access_mode"] == "manual"
    assert dev1.get("/api/repos").json() == [] and dev2.get("/api/repos").json() == []

    res = owner.post("/api/admin/groups", json={"name": "Backend", "description": "API"})
    assert res.status_code == 201, res.text
    gid = res.json()["id"]
    assert owner.post("/api/admin/groups", json={"name": "backend"}).status_code == 409
    assert owner.put(f"/api/admin/groups/{gid}/members/{s['id1']}").status_code == 204
    assert owner.put(f"/api/admin/groups/{gid}/members/{uuid.uuid4()}").status_code == 404
    granted = owner.put(f"/api/admin/groups/{gid}/repos/{s['repo1']}", json={"role": "viewer"})
    assert granted.status_code == 200 and granted.json()["member_ids"] == [s["id1"]]

    # Chỉ người trong nhóm thấy repo được cấp; repo kia và người ngoài nhóm thì không.
    assert [r["id"] for r in dev1.get("/api/repos").json()] == [s["repo1"]]
    assert dev1.get(f"/api/repos/{s['repo2']}").status_code == 404
    assert dev2.get("/api/repos").json() == []
    # viewer không đủ để quét lại; nâng nhóm lên maintainer thì được.
    assert dev1.post(f"/api/repos/{s['repo1']}/scan").status_code == 403
    assert owner.put(f"/api/admin/groups/{gid}/repos/{s['repo1']}",
                     json={"role": "maintainer"}).status_code == 200
    _age_scan(session, s["repo1"], 11)
    assert dev1.post(f"/api/repos/{s['repo1']}/scan").status_code == 200

    matrix = owner.get("/api/admin/access-matrix").json()
    assert {m["email"] for m in matrix["members"]} == {"dev1@acme.vn", "dev2@acme.vn"}
    cells = {(c["user_id"], c["repo_id"]): c for c in matrix["cells"]}
    assert cells[(s["id1"], s["repo1"])]["access"] == "maintainer"
    assert cells[(s["id1"], s["repo1"])]["via"] == ["Backend"]
    assert (s["id2"], s["repo1"]) not in cells and (s["id1"], s["repo2"]) not in cells

    # Quyền cấp riêng cộng với quyền nhóm: lấy mức cao nhất, ghi cả hai nguồn.
    assert owner.put(f"/api/repos/{s['repo1']}/access/{s['id1']}",
                     json={"role": "viewer"}).status_code == 200
    cell = next(c for c in owner.get("/api/admin/access-matrix").json()["cells"]
                if c["user_id"] == s["id1"] and c["repo_id"] == s["repo1"])
    assert cell["access"] == "maintainer" and cell["via"] == ["direct", "Backend"]

    # Xoá nhóm thì mất quyền do nhóm cấp (quyền cấp riêng còn).
    assert owner.delete(f"/api/admin/groups/{gid}").status_code == 204
    assert [r["id"] for r in dev1.get("/api/repos").json()] == [s["repo1"]]
    assert owner.delete(f"/api/repos/{s['repo1']}/access/{s['id1']}").status_code == 204
    assert dev1.get("/api/repos").json() == []

    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    for expected in ("group.created", "group.member_added", "group.repo_granted",
                     "group.deleted"):
        assert expected in actions


def test_matrix_lockdown_and_member_removal(app_factory: Factory, no_fallback: None,
                                            ops: None, tmp_path: Path,
                                            write_repo: RepoWriter, session: Session) -> None:
    s = _setup(app_factory, tmp_path, write_repo)
    owner = s["owner"]
    gid = owner.post("/api/admin/groups", json={"name": "Mobile"}).json()["id"]
    owner.put(f"/api/admin/groups/{gid}/members/{s['id2']}")

    # Repo ở chế độ tenant: mọi thành viên thấy ("workspace"); lockdown đưa về manual.
    assert owner.patch(f"/api/repos/{s['repo2']}", json={"access_mode": "tenant"}).status_code == 200
    cells = owner.get("/api/admin/access-matrix").json()["cells"]
    assert {(c["user_id"], c["via"][0]) for c in cells} == {(s["id1"], "workspace"),
                                                           (s["id2"], "workspace")}
    assert owner.post("/api/admin/access/lockdown").json() == {"changed": 1}
    assert owner.get("/api/admin/access-matrix").json()["cells"] == []
    assert owner.post("/api/admin/access/lockdown").json() == {"changed": 0}

    # Gỡ thành viên khỏi công ty thì rời luôn nhóm.
    assert owner.delete(f"/api/admin/users/{s['id2']}").status_code == 204
    session.expire_all()
    assert session.scalars(select(MemberGroupMember)).all() == []


def test_groups_are_enterprise_and_admin_only(app_factory: Factory, no_fallback: None,
                                              ops: None) -> None:
    teams = app_factory()
    register(teams, email="chu-nha@nhom.vn")  # Teams
    for method, url in (("get", "/api/admin/groups"), ("get", "/api/admin/access-matrix"),
                        ("post", "/api/admin/access/lockdown"),
                        ("get", "/api/admin/audit/export")):
        res = getattr(teams, method)(url)
        assert res.status_code == 403 and res.json()["code"] == "plan_limit", url

    owner = _activate(app_factory, _company(app_factory()))
    dev = app_factory()
    invite_and_accept(owner, dev, "dev@acme.vn")
    assert dev.get("/api/admin/groups").status_code == 403
    assert dev.get("/api/admin/access-matrix").status_code == 403
    assert dev.get("/api/admin/audit/export").status_code == 403


def test_export_audit(app_factory: Factory, no_fallback: None, ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    owner.post("/api/admin/groups", json={"name": "Backend"})
    owner.post("/api/admin/groups", json={"name": "=HYPERLINK(\"x\")"})

    res = owner.get("/api/admin/audit/export")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(res.text.lstrip("﻿"))))
    assert rows[0] == ["time", "action", "actor", "target", "ip", "details"]
    actions = [r[1] for r in rows[1:]]
    assert actions.count("group.created") == 2 and "platform.tenant_provisioned" in actions
    # Không ô nào bắt đầu bằng ký tự công thức.
    assert all(not cell.startswith(("=", "+", "@")) for r in rows[1:] for cell in r)

    as_json = owner.get("/api/admin/audit/export", params={"format": "json",
                                                           "action": "group.created"})
    items = as_json.json()["items"]
    assert len(items) == 2 and items[0]["actor"] == "owner@acme.vn"
    future = owner.get("/api/admin/audit/export",
                       params={"format": "json", "since": "2999-01-01T00:00:00Z"})
    assert future.json()["items"] == []

    # Việc xuất cũng được ghi lại.
    exported = [e for e in owner.get("/api/admin/audit").json()["items"]
                if e["action"] == "audit.exported"]
    assert len(exported) == 3 and exported[-1]["details"]["format"] == "csv"


def test_csv_safe_and_defaults() -> None:
    assert _csv_safe("=1+1") == "'=1+1" and _csv_safe("-5") == "'-5"
    assert _csv_safe("group.created") == "group.created" and _csv_safe("") == ""
