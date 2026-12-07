"""Nhật ký hoạt động (auth/audit.py, GET /api/admin/audit) và thư báo cho người bị tác động
(auth/notify.py). Thư được giữ trong LogMailer.outbox."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, invite_and_accept, register

from explorer.auth.audit import record
from explorer.mail import LogMailer, MailMessage
from explorer.store.models import AuditEvent, Tenant

NEW_PASSWORD = "mat-khau-moi-rat-dai-2"


def _outbox(c: TestClient) -> list[MailMessage]:
    mailer = c.app.state.mailer  # type: ignore[attr-defined]
    assert isinstance(mailer, LogMailer)
    return mailer.outbox


def _kinds(c: TestClient, to: str) -> list[str]:
    return [m.kind for m in _outbox(c) if m.to == to]


def _events(c: TestClient, **params: Any) -> list[dict[str, Any]]:
    res = c.get("/api/admin/audit", params=params)
    assert res.status_code == 200, res.text
    items: list[dict[str, Any]] = res.json()["items"]
    return items


def _actions(c: TestClient) -> list[str]:
    return [e["action"] for e in _events(c)]


def test_member_changes_are_logged_and_notified(app_factory: Callable[[], TestClient],
                                                no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme", plan="enterprise")
    member = app_factory()
    me = invite_and_accept(owner, member, "dev@acme.vn", role="developer")
    dev_id = me["id"]
    # Mới nhất trước: nhân viên đổi mật khẩu tạm, cấp tài khoản, tạo workspace. register() đặt
    # gói Enterprise thẳng trong DB (force_plan) nên không có sự kiện đổi gói; Enterprise cấp
    # tài khoản thay cho lời mời. Sự kiện tài khoản của nhân viên nằm trong nhật ký công ty.
    assert _actions(owner) == ["account.password_changed", "member.account_created",
                               "workspace.created"]
    created = _events(owner)[1]
    assert created["actor"]["email"] == "owner@acme.vn"
    assert created["target"]["email"] == "dev@acme.vn"
    assert created["details"] == {"email": "dev@acme.vn", "role": "developer"}
    assert "temp" not in str(created).lower()  # mật khẩu tạm không vào nhật ký

    # Đổi vai trò: một sự kiện, người bị đổi nhận thư.
    assert owner.patch(f"/api/admin/users/{dev_id}", json={"role": "admin"}).status_code == 200
    changed = _events(owner)[0]
    assert changed["action"] == "member.role_changed"
    assert changed["actor"]["email"] == "owner@acme.vn"
    assert changed["target"]["email"] == "dev@acme.vn"
    assert changed["details"] == {"from": "developer", "to": "admin"}
    assert changed["ip"]  # TestClient có địa chỉ client
    assert _kinds(owner, "dev@acme.vn")[-1] == "member_role_changed"

    # Gửi lại đúng giá trị cũ: không ghi, không gửi thư.
    before = len(_outbox(owner))
    assert owner.patch(f"/api/admin/users/{dev_id}", json={"role": "admin"}).status_code == 200
    assert _events(owner)[0]["id"] == changed["id"]
    assert len(_outbox(owner)) == before

    # Tài khoản công ty bị khoá là khoá cả tài khoản (users.is_active = False): theo quy ước
    # auth/notify.py không gửi thư cho tài khoản đã bị khoá toàn bộ. Cả khoá lẫn mở khoá đều ghi.
    owner.patch(f"/api/admin/users/{dev_id}", json={"is_active": False})
    assert _kinds(owner, "dev@acme.vn")[-1] == "member_role_changed"
    owner.patch(f"/api/admin/users/{dev_id}", json={"is_active": True})
    assert _actions(owner)[:2] == ["member.reactivated", "member.deactivated"]
    assert _kinds(owner, "dev@acme.vn")[-1] == "member_role_changed"

    # Gỡ khỏi workspace.
    assert owner.delete(f"/api/admin/users/{dev_id}").status_code == 204
    removed = _events(owner)[0]
    # Tài khoản công ty bị xoá hẳn khi gỡ, nên nhật ký giữ lại email.
    assert removed["action"] == "member.removed"
    assert removed["details"] == {"role": "admin", "email": "dev@acme.vn"}
    assert _kinds(owner, "dev@acme.vn")[-1] == "member_removed"
    # Thư báo không chứa link có token.
    mail = [m for m in _outbox(owner) if m.kind == "member_removed"][-1]
    assert "token=" not in mail.text and "Acme" in mail.subject


def test_failed_change_is_not_logged(app_factory: Callable[[], TestClient],
                                     no_fallback: None) -> None:
    owner = app_factory()
    me = register(owner, email="owner@acme.vn", company="Acme", plan="enterprise")
    before = _actions(owner)
    # Owner cuối cùng không tự hạ quyền được (409): không có sự kiện.
    res = owner.patch(f"/api/admin/users/{me['id']}", json={"role": "admin"})
    assert res.status_code == 409
    assert _actions(owner) == before


def test_rollback_drops_event(session: Session) -> None:
    tenant = Tenant(slug="rollback-test", name="Rollback")
    session.add(tenant)
    session.commit()
    record(session, "workspace.renamed", tenant_id=tenant.id, details={"from": "a", "to": "b"})
    session.flush()
    session.rollback()
    count = session.scalar(select(func.count()).select_from(AuditEvent)
                           .where(AuditEvent.tenant_id == tenant.id))
    assert count == 0


def test_filter_and_pagination(app_factory: Callable[[], TestClient],
                               no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme")  # Teams: có lời mời
    for i in range(5):
        assert owner.post("/api/admin/invites",
                          json={"email": f"u{i}@acme.vn"}).status_code == 201
    invites = _events(owner, action="invite.created")
    assert [e["details"]["email"] for e in invites] == [f"u{i}@acme.vn" for i in (4, 3, 2, 1, 0)]

    first = owner.get("/api/admin/audit", params={"limit": 2}).json()
    assert len(first["items"]) == 2 and first["next_before"] == first["items"][-1]["id"]
    second = owner.get("/api/admin/audit",
                       params={"limit": 2, "before": first["next_before"]}).json()
    ids = [e["id"] for e in first["items"] + second["items"]]
    assert len(set(ids)) == 4
    assert [e["id"] for e in _events(owner)][:4] == ids
    # Trang cuối không có next_before.
    rest = owner.get("/api/admin/audit", params={"limit": 100}).json()
    assert rest["next_before"] is None
    assert owner.get("/api/admin/audit", params={"action": "khong-co"}).status_code == 422


def test_audit_is_admin_only_and_tenant_scoped(app_factory: Callable[[], TestClient],
                                               no_fallback: None) -> None:
    acme = app_factory()
    register(acme, email="owner@acme.vn", company="Acme")
    beta = app_factory()
    register(beta, email="owner@beta.vn", company="Beta")
    acme.patch("/api/workspace", json={"name": "Acme mới"})
    acme_event = _events(acme)[0]
    assert acme_event["action"] == "workspace.renamed"

    # Workspace khác không thấy, kể cả khi truyền id sự kiện của Acme làm `before`.
    assert all(e["details"].get("to") != "Acme mới" for e in _events(beta))
    page = beta.get("/api/admin/audit", params={"before": acme_event["id"]}).json()
    assert [e["action"] for e in page["items"]] == ["workspace.created"]

    member = app_factory()
    invite_and_accept(acme, member, "dev@acme.vn", role="developer")
    assert member.get("/api/admin/audit").status_code == 403


def test_password_change_and_reset_notify(app_factory: Callable[[], TestClient],
                                          no_fallback: None) -> None:
    c = app_factory()
    register(c, email="an@acme.vn", company="Acme")
    res = c.post("/api/me/password", json={"current_password": PASSWORD,
                                           "new_password": NEW_PASSWORD})
    assert res.status_code == 204, res.text
    mail = [m for m in _outbox(c) if m.kind == "password_changed" and m.to == "an@acme.vn"]
    assert len(mail) == 1 and "/forgot-password" in mail[0].text
    # Sự kiện tài khoản không nằm trong nhật ký workspace.
    assert "account.password_changed" not in _actions(c)

    anon = app_factory()
    anon.post("/api/auth/password/forgot", json={"email": "an@acme.vn"})
    reset = [m for m in _outbox(anon) if m.kind == "reset_password"][-1].text
    token = reset.split("token=", 1)[1].split()[0]
    assert anon.post("/api/auth/password/reset",
                     json={"token": token, "password": PASSWORD}).status_code == 204
    kinds = [m.kind for m in _outbox(anon) if m.to == "an@acme.vn"]
    assert kinds.count("password_changed") == 2


def test_members_show_email_verified(app_factory: Callable[[], TestClient],
                                     no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme", plan="enterprise")
    member = app_factory()
    invite_and_accept(owner, member, "dev@acme.vn")
    flags = {u["email"]: u["email_verified"] for u in owner.get("/api/admin/users").json()}
    # Nhận lời mời bằng link không tính là xác minh email.
    assert flags == {"owner@acme.vn": False, "dev@acme.vn": False}


def test_repo_access_mode_is_logged(app_factory: Callable[[], TestClient], no_fallback: None,
                                    session: Session) -> None:
    """Đổi chế độ quyền repo ghi sự kiện kèm tên repo, không ghi đường dẫn máy chủ."""
    from explorer.store.models import Repo

    owner = app_factory()
    register(owner, email="owner@acme.vn", company="Acme", plan="enterprise")
    tenant_id = session.scalar(select(Tenant.id).where(Tenant.name == "Acme"))
    repo = Repo(tenant_id=tenant_id, name="demo", source_path="/srv/secret/demo")
    session.add(repo)
    session.commit()
    res = owner.patch(f"/api/repos/{repo.id}", json={"access_mode": "manual"})
    assert res.status_code == 200, res.text
    event = _events(owner)[0]
    assert event["action"] == "repo.access_mode_changed"
    assert event["details"] == {"repo_id": str(repo.id), "name": "demo", "from": "tenant",
                                "to": "manual"}
    assert "/srv/secret" not in str(event)
