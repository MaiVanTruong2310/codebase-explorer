"""Admin công ty Enterprise cấp tài khoản cho nhân viên: mật khẩu tạm, nhập hàng loạt, cấp lại,
khoá, gỡ; lời mời bị tắt; tài khoản cá nhân không vào được (auth/provisioning.py,
api/routers/admin_users.py)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import FakeGitHub, _location, github, github_flow, register  # noqa: F401
from test_enterprise_company import NEW_PASSWORD, OPS, _activate, _company, _login
from test_github_app_api import FakeApp, _user_inst, connect, gh  # noqa: F401

from explorer.auth.workspaces import WorkspaceError, add_member
from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent, User, UserIdentity

Factory = Callable[[], TestClient]
KEY = "khoa-operator-dung-cho-test-1234567890"


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _members(c: TestClient) -> dict[str, dict[str, Any]]:
    rows: list[dict[str, Any]] = c.get("/api/admin/users").json()
    return {u["email"]: u for u in rows}


def test_admin_provisions_member_with_temp_password(app_factory: Factory, no_fallback: None,
                                                    ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    res = owner.post("/api/admin/members", json={
        "email": "Dev@Acme.vn", "name": "Lập trình viên", "job_title": "Backend",
        "role": "developer", "ttl_hours": 24})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["user"]["email"] == "dev@acme.vn" and body["user"]["role"] == "developer"
    assert body["user"]["account_kind"] == "managed" and body["user"]["pending_activation"]
    assert datetime.fromisoformat(body["expires_at"]) < datetime.now(UTC) + timedelta(hours=25)
    # Danh sách thành viên chỉ báo "chờ kích hoạt", không có mật khẩu.
    listed = _members(owner)["dev@acme.vn"]
    assert listed["pending_activation"] is True and body["temp_password"] not in str(listed)

    dev = app_factory()
    temp = body["temp_password"]
    assert _login(dev, "dev@acme.vn", temp).json()["must_change_password"] is True
    assert dev.get("/api/repos").status_code == 403
    assert dev.post("/api/me/password", json={"current_password": temp,
                                              "new_password": NEW_PASSWORD}).status_code == 204
    assert dev.get("/api/repos").status_code == 200
    assert _members(owner)["dev@acme.vn"]["pending_activation"] is False
    assert dev.post("/api/workspaces", json={"name": "Riêng"}).status_code == 400
    assert dev.get("/api/admin/users").status_code == 403  # developer không quản trị

    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "member.account_created" in actions


def test_provision_rules(app_factory: Factory, no_fallback: None, ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory(), seat_limit=10))

    def create(**over: Any) -> Any:
        return owner.post("/api/admin/members", json={"email": "a@acme.vn", **over})

    assert create(email="a@khac.vn").status_code == 400  # ngoài domain công ty
    assert create(email="a@gmail.com").status_code == 400
    assert create(role="owner").status_code == 422  # owner chỉ do Operator cấp
    assert create().status_code == 201
    assert create().status_code == 409  # trùng email
    # Đăng ký cá nhân bằng email công ty bị chặn khi domain đã xác minh.
    personal = app_factory().post("/api/auth/register", json={
        "company_name": "X", "name": "x", "email": "ca-nhan@acme.vn",
        "password": "mat-khau-du-dai-1", "accept_terms": True})
    assert personal.status_code == 400
    # Tài khoản cá nhân đã xác minh, có từ trước khi xác minh domain: không chuyển thành managed.
    factory = owner.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        db.add(User(email="ca-nhan@acme.vn", email_verified_at=datetime.now(UTC)))
        db.commit()
    assert create(email="ca-nhan@acme.vn").status_code == 409

    # Lời mời bị tắt ở Enterprise; Teams thì không có cấp tài khoản.
    res = owner.post("/api/admin/invites", json={"email": "x@acme.vn"})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    teams = app_factory()
    register(teams, email="chu-nha@nhom.vn")  # Teams
    res = teams.post("/api/admin/members", json={"email": "a@nhom.vn"})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"


def test_personal_account_cannot_join_enterprise(app_factory: Factory, no_fallback: None,
                                                 ops: None, session: Session) -> None:
    created = _company(app_factory())
    person = User(email="ca-nhan@acme.vn")
    session.add(person)
    session.flush()
    with pytest.raises(WorkspaceError):
        add_member(session, uuid.UUID(created["company"]["id"]), person, "developer")


def test_bulk_provision_rows_are_independent(app_factory: Factory, no_fallback: None,
                                             ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory(), seat_limit=3))  # owner + 2 chỗ
    rows = [{"email": "a@acme.vn"}, {"email": "a@acme.vn"}, {"email": "b@khac.vn"},
            {"email": "c@acme.vn", "role": "read_only"}, {"email": "d@acme.vn"}]
    res = owner.post("/api/admin/members/bulk", json={"members": rows})
    assert res.status_code == 200, res.text
    out = res.json()["results"]
    assert [r["ok"] for r in out] == [True, False, False, True, False]
    assert "đã có tài khoản" in out[1]["error"] and "domain" in out[2]["error"]
    assert "chỗ" in out[4]["error"]  # hết seat ở dòng cuối, các dòng trước vẫn được tạo
    assert out[0]["credential"]["temp_password"] and out[1]["credential"] is None
    assert set(_members(owner)) == {"owner@acme.vn", "a@acme.vn", "c@acme.vn"}
    assert owner.post("/api/admin/members/bulk", json={"members": []}).status_code == 422


def test_reissue_lock_and_remove_member(app_factory: Factory, no_fallback: None, ops: None,
                                        session: Session) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    dev = app_factory()
    res = owner.post("/api/admin/members", json={"email": "dev@acme.vn"})
    dev_id, first = res.json()["user"]["id"], res.json()["temp_password"]
    assert _login(dev, "dev@acme.vn", first).status_code == 200

    # Cấp lại: mật khẩu cũ và phiên đang mở mất hiệu lực.
    again = owner.post(f"/api/admin/users/{dev_id}/temp-password", json={})
    assert again.status_code == 200, again.text
    second = again.json()["temp_password"]
    assert second != first and dev.get("/api/me").status_code == 401
    assert _login(app_factory(), "dev@acme.vn", first).status_code == 401
    assert _login(dev, "dev@acme.vn", second).status_code == 200

    # Khoá cả tài khoản, mở lại thì đăng nhập được.
    assert owner.patch(f"/api/admin/users/{dev_id}", json={"is_active": False}).status_code == 200
    assert dev.get("/api/me").status_code == 401
    assert _login(app_factory(), "dev@acme.vn", second).status_code == 401
    assert owner.patch(f"/api/admin/users/{dev_id}", json={"is_active": True}).status_code == 200
    assert _login(app_factory(), "dev@acme.vn", second).status_code == 200

    # Admin không cấp lại mật khẩu của owner.
    admin_res = owner.post("/api/admin/members", json={"email": "ad@acme.vn", "role": "admin"})
    admin = app_factory()
    temp = admin_res.json()["temp_password"]
    assert _login(admin, "ad@acme.vn", temp).status_code == 200
    assert admin.post("/api/me/password", json={"current_password": temp,
                                                "new_password": NEW_PASSWORD}).status_code == 204
    owner_id = _members(owner)["owner@acme.vn"]["id"]
    assert admin.post(f"/api/admin/users/{owner_id}/temp-password",
                      json={}).status_code == 403

    # Gỡ khỏi công ty là xoá tài khoản; email dùng lại được.
    assert owner.delete(f"/api/admin/users/{dev_id}").status_code == 204
    session.expire_all()
    assert session.scalar(select(User).where(User.email == "dev@acme.vn")) is None
    assert owner.post("/api/admin/members", json={"email": "dev@acme.vn"}).status_code == 201


def test_company_delete_is_operator_only(app_factory: Factory, no_fallback: None, ops: None,
                                         session: Session) -> None:
    operator = app_factory()
    created = _company(operator)
    owner = _activate(app_factory, created)
    assert owner.post("/api/admin/members", json={"email": "dev@acme.vn"}).status_code == 201
    res = owner.request("DELETE", "/api/workspace", json={"confirm_name": "Công ty Acme"})
    assert res.status_code == 403

    url = f"/api/ops/companies/{created['company']['id']}"
    wrong = operator.request("DELETE", url, headers=OPS, json={"confirm_name": "sai"})
    assert wrong.status_code == 400
    ok = operator.request("DELETE", url, headers=OPS, json={"confirm_name": "Công ty Acme"})
    assert ok.status_code == 204
    session.expire_all()
    assert session.scalars(select(User)).all() == []  # tài khoản nhân viên đi theo công ty
    deleted = session.scalars(select(AuditEvent.action)
                              .where(AuditEvent.action == "platform.tenant_deleted")).all()
    assert len(deleted) == 1


def test_managed_account_cannot_be_claimed_through_oauth(
        app_factory: Factory, github: FakeGitHub, no_fallback: None,  # noqa: F811
        ops: None, session: Session) -> None:
    """Tài khoản do công ty cấp chưa xác minh email theo thiết kế, nhưng không được nhận lại
    qua GitHub/Google như tài khoản cá nhân bị chiếm chỗ: không gắn danh tính cá nhân, không
    xoá mật khẩu do công ty quản lý."""
    owner = _activate(app_factory, _company(app_factory()))
    github.add("m", 7001, "chu-gh", [("owner@acme.vn", True)])
    loc = _location(github_flow(app_factory(), "m"))
    assert loc.path == "/login" and loc.params["error"] == "managed_no_link"
    # Tài khoản còn nguyên: mật khẩu dùng được, chưa có danh tính GitHub nào.
    assert owner.get("/api/me").json()["github_login"] is None
    assert _login(app_factory(), "owner@acme.vn", NEW_PASSWORD).status_code == 200
    session.expire_all()
    assert session.scalars(select(UserIdentity)).all() == []


def test_managed_admin_connects_github_without_linking_identity(
        app_factory: Factory, gh: tuple[FakeGitHub, FakeApp],  # noqa: F811
        ops: None, session: Session) -> None:
    """Owner do công ty cấp vẫn kết nối GitHub App (chứng minh quyền trên installation), nhưng
    danh tính GitHub cá nhân không được lưu: không thành đường đăng nhập thứ hai."""
    oauth, app = gh
    owner = _activate(app_factory, _company(app_factory()))
    oauth.add("k", 5150, "owner-gh", [("owner@acme.vn", True)])
    app.by_user["tok-k"] = [_user_inst(70, 5150, "owner-gh")]
    loc = connect(owner, "k")
    assert loc.params["github"] == "connected", loc
    status = owner.get("/api/github/status").json()
    assert [i["installation_id"] for i in status["installations"]] == [70]
    assert owner.get("/api/me").json()["github_login"] is None
    session.expire_all()
    assert session.scalars(select(UserIdentity)).all() == []
    # GitHub đó không đăng nhập được vào tài khoản công ty.
    loc = _location(github_flow(app_factory(), "k"))
    assert loc.path == "/login" and loc.params["error"] == "managed_no_link"


def test_github_install_callback_applies_account_gates(
        app_factory: Factory, gh: tuple[FakeGitHub, FakeApp],  # noqa: F811
        ops: None, session: Session) -> None:
    """Callback cài App không đi qua get_principal, nên phải tự chặn tài khoản đang dùng mật
    khẩu tạm chưa đổi (trước đây vẫn gắn được installation)."""
    oauth, app = gh
    owner = _activate(app_factory, _company(app_factory()))
    oauth.add("k", 5150, "owner-gh", [("owner@acme.vn", True)])
    app.by_user["tok-k"] = [_user_inst(70, 5150, "owner-gh")]
    start = _location(owner.get("/api/auth/github/install", params={"step": "authorize"}))
    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None
    user.must_change_password = True
    session.commit()
    res = owner.get("/api/auth/github/callback",
                    params={"code": "k", "state": start.params["state"]})
    assert _location(res).params["github_error"] == "password_change_required"
    user.must_change_password = False
    session.commit()
    assert owner.get("/api/github/status").json()["installations"] == []

