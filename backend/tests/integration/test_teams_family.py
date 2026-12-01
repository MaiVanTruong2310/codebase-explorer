"""Teams kiểu Google Family: chỉ có chủ nhà và thành viên, chủ nhà không khoá tài khoản hay
theo dõi hoạt động của thành viên (core/plans.py, docs/design/enterprise-plan.md).
Enterprise vẫn giữ đủ vai trò và quyền kiểm soát."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient
from test_auth_api import invite_and_accept, register


def _invite(c: TestClient, email: str, role: str) -> int:
    return c.post("/api/admin/invites", json={"email": email, "role": role}).status_code


def test_teams_only_has_owner_and_member(app_factory: Callable[[], TestClient],
                                         no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")  # gói Teams
    for role in ("admin", "read_only"):
        res = owner.post("/api/admin/invites", json={"email": "a@acme.vn", "role": role})
        assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    assert owner.get("/api/admin/invites").json() == []  # không tạo lời mời nào

    member = app_factory()
    dev = invite_and_accept(owner, member, "dev@acme.vn", role="developer")
    for role in ("admin", "read_only"):
        res = owner.patch(f"/api/admin/users/{dev['id']}", json={"role": role})
        assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    users = {u["email"]: u["role"] for u in owner.get("/api/admin/users").json()}
    assert users["dev@acme.vn"] == "developer"


def test_teams_owner_removes_but_does_not_suspend(app_factory: Callable[[], TestClient],
                                                  no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    member = app_factory()
    dev = invite_and_accept(owner, member, "dev@acme.vn")
    res = owner.patch(f"/api/admin/users/{dev['id']}", json={"is_active": False})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    assert member.get("/api/repos").status_code == 200  # không bị khoá
    # Chủ nhà chỉ gỡ khỏi workspace; thành viên còn tài khoản và tự rời được.
    assert owner.delete(f"/api/admin/users/{dev['id']}").status_code == 204
    assert member.get("/api/me").json()["tenant_id"] is None


def test_teams_hides_member_login_activity(app_factory: Callable[[], TestClient],
                                           no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    member = app_factory()
    invite_and_accept(owner, member, "dev@acme.vn")
    users = owner.get("/api/admin/users").json()
    assert all(u["last_login_at"] is None for u in users)


def test_enterprise_keeps_company_controls(app_factory: Callable[[], TestClient],
                                           no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="enterprise")
    # Enterprise không dùng lời mời; nhân viên vào bằng tài khoản do admin cấp.
    assert _invite(owner, "a@acme.vn", "admin") == 403
    for email, role in (("a@acme.vn", "admin"), ("r@acme.vn", "read_only")):
        res = owner.post("/api/admin/members", json={"email": email, "role": role})
        assert res.status_code == 201, res.text
    member = app_factory()
    dev = invite_and_accept(owner, member, "dev@acme.vn")
    res = owner.patch(f"/api/admin/users/{dev['id']}", json={"is_active": False})
    assert res.status_code == 200 and res.json()["is_active"] is False
    assert owner.get("/api/admin/login-ips").status_code == 200
