"""Workspace kiểu tổ chức của Supabase: một tài khoản nhiều workspace, chuyển workspace, mời
người đã có tài khoản, rời và xoá workspace (api/routers/workspaces.py, auth/workspaces.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from test_auth_api import PASSWORD, register


def _invite(admin: TestClient, email: str, role: str = "developer") -> str:
    res = admin.post("/api/admin/invites", json={"email": email, "role": role})
    assert res.status_code == 201, res.text
    token: str = res.json()["link"].rsplit("/", 1)[1]
    return token


def _verify_email(c: TestClient, email: str) -> None:
    """Bấm link xác minh mới nhất gửi tới `email` (nhận lời mời bằng tài khoản có sẵn cần
    email đã xác minh, xem auth/email_flow.py)."""
    c.post("/api/me/email/verification")
    mailer = c.app.state.mailer  # type: ignore[attr-defined]
    text = [m for m in mailer.outbox if m.kind == "verify_email" and m.to == email][-1].text
    token = text.split("token=", 1)[1].split()[0]
    assert c.post("/api/auth/email/verify", json={"token": token}).status_code == 200


def _names(c: TestClient) -> list[tuple[str, str, bool]]:
    rows: list[dict[str, Any]] = c.get("/api/workspaces").json()
    return sorted((r["name"], r["role"], r["current"]) for r in rows)


def test_existing_account_joins_second_workspace(app_factory: Callable[[], TestClient],
                                                 no_fallback: None) -> None:
    acme = app_factory()
    register(acme, email="owner@acme.vn", company="Acme")  # Teams: nhóm hợp tác
    lan = app_factory()
    register(lan, email="lan@beta.vn", company="Beta")

    token = _invite(acme, "lan@beta.vn", role="developer")
    preview = app_factory().get(f"/api/invites/{token}").json()
    assert preview["has_account"] is True and preview["tenant_name"] == "Acme"
    # Email đã có tài khoản: không tạo tài khoản mới bằng mật khẩu, phải đăng nhập rồi tham gia.
    res = app_factory().post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 409
    # Người khác đăng nhập (sai email) không dùng được link bị lộ.
    assert acme.post(f"/api/invites/{token}/join").status_code == 403
    assert app_factory().post(f"/api/invites/{token}/join").status_code == 401
    # Đúng email nhưng chưa xác minh thì chưa tham gia được.
    blocked = lan.post(f"/api/invites/{token}/join")
    assert blocked.status_code == 403 and blocked.json()["detail"] == "email_unverified"
    _verify_email(lan, "lan@beta.vn")

    joined = lan.post(f"/api/invites/{token}/join")
    assert joined.status_code == 200, joined.text
    assert joined.json()["tenant_name"] == "Acme" and joined.json()["role"] == "developer"
    assert _names(lan) == [("Acme", "developer", True), ("Beta", "owner", False)]
    assert lan.post(f"/api/invites/{token}/join").status_code == 404  # link đã dùng

    # Chuyển qua lại; vai trò theo workspace đang chọn.
    beta_id = next(r["id"] for r in lan.get("/api/workspaces").json() if r["name"] == "Beta")
    me = lan.post(f"/api/workspaces/{beta_id}/switch").json()
    assert me["tenant_name"] == "Beta" and me["role"] == "owner"
    assert lan.get("/api/admin/users").status_code == 200
    acme_id = next(r["id"] for r in lan.get("/api/workspaces").json() if r["name"] == "Acme")
    lan.post(f"/api/workspaces/{acme_id}/switch")
    assert lan.get("/api/admin/users").status_code == 403  # developer ở Acme
    # Không chuyển được sang workspace của người khác.
    assert acme.post(f"/api/workspaces/{beta_id}/switch").status_code == 404
    # Mời lại người đã là thành viên thì báo trùng.
    assert acme.post("/api/admin/invites",
                     json={"email": "lan@beta.vn"}).status_code == 409


def test_create_rename_leave_delete(app_factory: Callable[[], TestClient],
                                    no_fallback: None) -> None:
    c = app_factory()
    register(c, email="an@acme.vn", company="Acme")
    created = c.post("/api/workspaces", json={"name": "Dự án phụ"})
    assert created.status_code == 201, created.text
    assert created.json()["tenant_name"] == "Dự án phụ" and created.json()["role"] == "owner"
    assert created.json()["plan"] == "starter"
    assert c.post("/api/workspaces", json={"name": "a"}).status_code == 422

    renamed = c.patch("/api/workspace", json={"name": "Dự án chính"}).json()
    assert renamed["tenant_name"] == "Dự án chính"
    assert renamed["tenant_slug"] == created.json()["tenant_slug"]  # slug giữ nguyên

    # Owner cuối cùng không rời được; xoá phải gõ đúng tên.
    assert c.post("/api/workspace/leave").status_code == 409
    assert c.request("DELETE", "/api/workspace",
                     json={"confirm_name": "sai tên"}).status_code == 400
    assert c.request("DELETE", "/api/workspace",
                     json={"confirm_name": "Dự án chính"}).status_code == 204
    me = c.get("/api/me").json()
    assert me["tenant_name"] == "Acme"  # phiên tự chuyển về workspace còn lại
    assert _names(c) == [("Acme", "owner", True)]


def test_member_leaves_and_admin_removes(app_factory: Callable[[], TestClient],
                                         no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme")  # Teams
    member = app_factory()
    res = member.post(f"/api/invites/{_invite(owner, 'dev@acme.vn')}/accept",
                      json={"password": PASSWORD})
    assert res.status_code == 201 and res.json()["role"] == "developer"
    left = member.post("/api/workspace/leave").json()
    assert left["tenant_id"] is None and left["onboarding"] == "workspace"
    assert [u["email"] for u in owner.get("/api/admin/users").json()] == ["owner@acme.vn"]

    # Mời lại được sau khi rời; admin gỡ thành viên.
    _verify_email(member, "dev@acme.vn")
    joined = member.post(f"/api/invites/{_invite(owner, 'dev@acme.vn', 'developer')}/join")
    assert joined.status_code == 200 and joined.json()["role"] == "developer"
    dev_id = joined.json()["id"]
    assert owner.delete(f"/api/admin/users/{dev_id}").status_code == 204
    assert member.get("/api/me").json()["tenant_id"] is None
    # Gói dịch vụ chỉ owner đổi được.
    assert owner.put("/api/tenant/plan", json={"plan": "pro"}).status_code == 200


def test_one_free_workspace_per_account(app_factory: Callable[[], TestClient],
                                        no_fallback: None) -> None:
    """Workspace Starter thứ hai của cùng một owner bị chặn (né hạn mức 1 repo)."""
    c = app_factory()
    register(c, email="an@acme.vn", company="Acme")  # Teams, không tính là workspace miễn phí
    assert c.post("/api/workspaces", json={"name": "Free một"}).status_code == 201
    second = c.post("/api/workspaces", json={"name": "Free hai"})
    assert second.status_code == 400 and "Starter" in second.json()["detail"]


def test_downgrade_blocked_while_seats_exceed_new_plan(app_factory: Callable[[], TestClient],
                                                       no_fallback: None) -> None:
    """Teams có lời mời đang chờ (2 seat) không hạ được xuống Pro (1 người)."""
    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme")
    _invite(owner, "dev@acme.vn")
    blocked = owner.put("/api/tenant/plan", json={"plan": "pro"})
    assert blocked.status_code == 403, blocked.text
    assert owner.get("/api/tenant/plan").json()["plan"] == "teams"
