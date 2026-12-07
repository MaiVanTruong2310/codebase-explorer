"""Đợt rà soát bảo mật thứ ba: token MCP bị thu hồi cùng phiên, refresh kiểm lại người dùng,
liệt kê/thu hồi kết nối MCP, đổi thiết bị MFA, admin/Operator gỡ MFA, link đặt lại mật khẩu
cũ, lấy lại email công ty khi kẻ chiếm chỗ có thêm thành viên, header bảo mật, form liên hệ."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, invite_and_accept, provision_and_activate, register
from test_enterprise_company import NEW_PASSWORD, OPS, _activate, _company
from test_mcp_connector import CALLBACK, connect, mcp
from test_mfa_api import Clock, clock, enable_mfa, mfa_key  # noqa: F401  (là fixture)

from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import Membership, Tenant, User

Factory = Callable[[], TestClient]
KEY = "khoa-operator-dung-cho-test-1234567890"


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


@pytest.fixture()
def owner(app_factory: Factory, no_fallback: None) -> TestClient:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    return c


def _refresh(c: TestClient, tokens: dict[str, Any]) -> Any:
    return c.post("/api/oauth/token", data={"grant_type": "refresh_token",
                                            "refresh_token": tokens["refresh_token"],
                                            "client_id": tokens["client_id"]})


def _audit_actions(c: TestClient) -> list[str]:
    return [e["action"] for e in c.get("/api/admin/audit").json()["items"]]


# --- Token MCP ---

def test_password_change_revokes_mcp_tokens(owner: TestClient) -> None:
    tokens = connect(owner)
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 200
    res = owner.post("/api/me/password", json={"current_password": PASSWORD,
                                               "new_password": PASSWORD + "-moi"})
    assert res.status_code == 204, res.text
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 401
    assert _refresh(owner, tokens).json()["error"] == "invalid_grant"


def test_list_and_revoke_mcp_grants(app_factory: Factory, owner: TestClient) -> None:
    tokens = connect(owner)
    grants = owner.get("/api/me/mcp-tokens").json()
    assert len(grants) == 1 and grants[0]["client_name"] == "Claude"
    assert grants[0]["workspace_name"] == "Acme"
    family = grants[0]["family_id"]

    stranger = app_factory()
    register(stranger, email="khac@globex.vn", company="Globex")
    assert stranger.delete(f"/api/me/mcp-tokens/{family}").status_code == 404
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 200

    assert owner.delete(f"/api/me/mcp-tokens/{family}").status_code == 204
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 401
    assert _refresh(owner, tokens).json()["error"] == "invalid_grant"
    assert owner.get("/api/me/mcp-tokens").json() == []


def test_refresh_denied_for_deactivated_user(owner: TestClient, session: Session) -> None:
    tokens = connect(owner)
    session.execute(update(User).where(User.email == "owner@acme.vn").values(is_active=False))
    session.commit()
    res = _refresh(owner, tokens)
    assert res.status_code == 400 and res.json()["error"] == "invalid_grant"


def test_removed_member_mcp_access_is_revoked(app_factory: Factory, owner: TestClient,
                                              session: Session) -> None:
    member = app_factory()
    invite_and_accept(owner, member, "dev@acme.vn")
    tokens = connect(member)
    user = session.scalar(select(User).where(User.email == "dev@acme.vn"))
    assert user is not None
    assert owner.delete(f"/api/admin/users/{user.id}").status_code == 204
    assert _refresh(member, tokens).json()["error"] == "invalid_grant"


def test_offline_access_refresh_keeps_granted_scope(owner: TestClient) -> None:
    tokens = connect(owner)
    res = owner.post("/api/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": tokens["client_id"], "scope": "read:graph offline_access"})
    assert res.status_code == 200, res.text
    assert res.json()["scope"] == "read:graph"


def test_register_rejects_odd_grant_types_and_large_body(owner: TestClient) -> None:
    res = owner.post("/api/oauth/register", json={"redirect_uris": [CALLBACK],
                                                  "grant_types": [{}]})
    assert res.status_code == 400 and res.json()["error"] == "invalid_client_metadata"
    huge = {"redirect_uris": [CALLBACK], "client_name": "x" * 200_000}
    res = owner.post("/api/oauth/register", json=huge)
    assert res.status_code == 400 and res.json()["error"] == "invalid_client_metadata"


def test_register_redirect_with_fragment_is_rejected(owner: TestClient) -> None:
    res = owner.post("/api/oauth/register",
                     json={"redirect_uris": ["http://localhost:3000/cb#frag"]})
    assert res.status_code == 400


# --- MFA ---

def test_change_mfa_device_keeps_mfa_until_confirmed(
        owner: TestClient, mfa_key: None, clock: Clock) -> None:  # noqa: F811
    old, _ = enable_mfa(owner, clock)
    wrong = owner.post("/api/me/mfa/change", json={"password": PASSWORD, "code": "000000"})
    assert wrong.status_code == 400
    start = owner.post("/api/me/mfa/change",
                       json={"password": PASSWORD, "code": clock.code(old)})
    assert start.status_code == 200, start.text
    new = start.json()["secret"]
    assert new != old
    clock.tick()
    # Chưa xác nhận: MFA vẫn bật, mã thiết bị cũ vẫn dùng được.
    assert owner.get("/api/me/mfa").json()["enabled"] is True
    assert owner.post("/api/me/mfa/recovery-codes",
                      json={"code": clock.code(old)}).status_code == 200
    clock.tick()
    done = owner.post("/api/me/mfa/change/confirm", json={"code": clock.code(new)})
    assert done.status_code == 200, done.text
    assert len(done.json()["codes"]) == 10
    clock.tick()
    assert owner.post("/api/me/mfa/recovery-codes",
                      json={"code": clock.code(old)}).status_code == 400
    clock.tick()
    assert owner.post("/api/me/mfa/recovery-codes",
                      json={"code": clock.code(new)}).status_code == 200


def test_change_device_allowed_when_company_requires_mfa(
        app_factory: Factory, no_fallback: None, ops: None, mfa_key: None,  # noqa: F811
        clock: Clock) -> None:  # noqa: F811
    owner = _activate(app_factory, _company(app_factory()))
    setup = owner.post("/api/me/mfa/setup", json={"password": NEW_PASSWORD}).json()
    res = owner.post("/api/me/mfa/enable", json={"code": clock.code(setup["secret"])})
    codes = res.json()["codes"]
    clock.tick()
    assert owner.put("/api/admin/policy", json={"require_mfa": True}).status_code == 200
    # Mất điện thoại cũ: dùng mã khôi phục để chuyển sang thiết bị mới.
    start = owner.post("/api/me/mfa/change",
                       json={"password": NEW_PASSWORD, "recovery_code": codes[0]})
    assert start.status_code == 200, start.text
    done = owner.post("/api/me/mfa/change/confirm",
                      json={"code": clock.code(start.json()["secret"])})
    assert done.status_code == 200, done.text
    assert "account.mfa_device_changed" in _audit_actions(owner)


def test_admin_resets_member_mfa(app_factory: Factory, no_fallback: None, ops: None,
                                 mfa_key: None, clock: Clock,  # noqa: F811
                                 session: Session) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    member = app_factory()
    provision_and_activate(owner, member, "dev@acme.vn")
    setup = member.post("/api/me/mfa/setup", json={"password": PASSWORD}).json()
    assert member.post("/api/me/mfa/enable",
                       json={"code": clock.code(setup["secret"])}).status_code == 200
    user = session.scalar(select(User).where(User.email == "dev@acme.vn"))
    owner_user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None and owner_user is not None

    assert owner.post(f"/api/admin/users/{owner_user.id}/mfa/reset").status_code == 403
    assert owner.post(f"/api/admin/users/{user.id}/mfa/reset").status_code == 204
    assert member.get("/api/me").status_code == 401  # mọi phiên của người đó bị thu hồi
    assert owner.post(f"/api/admin/users/{user.id}/mfa/reset").status_code == 409
    assert "member.mfa_reset" in _audit_actions(owner)


def test_operator_resets_owner_mfa(app_factory: Factory, no_fallback: None, ops: None,
                                   mfa_key: None, clock: Clock,  # noqa: F811
                                   session: Session) -> None:
    created = _company(app_factory())
    owner = _activate(app_factory, created)
    setup = owner.post("/api/me/mfa/setup", json={"password": NEW_PASSWORD}).json()
    assert owner.post("/api/me/mfa/enable",
                      json={"code": clock.code(setup["secret"])}).status_code == 200
    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None
    url = f"/api/ops/companies/{created['company']['id']}/users/{user.id}/mfa/reset"
    operator = app_factory()
    assert operator.post(url, json={"reason": "ngắn"}).status_code in (401, 422)
    res = operator.post(url, headers=OPS, json={"reason": "Đã gọi điện xác minh với owner"})
    assert res.status_code == 204, res.text
    assert owner.get("/api/me").status_code == 401


# --- Mật khẩu tạm và link đặt lại mật khẩu cũ ---

def test_old_reset_link_cannot_skip_new_temp_password(app_factory: Factory, no_fallback: None,
                                                      ops: None, session: Session) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    member = app_factory()
    provision_and_activate(owner, member, "dev@acme.vn")
    visitor = app_factory()
    assert visitor.post("/api/auth/password/forgot",
                        json={"email": "dev@acme.vn"}).status_code == 202
    mailer = visitor.app.state.mailer  # type: ignore[attr-defined]
    text = [m for m in mailer.outbox if m.kind == "reset_password"][-1].text
    token = text.split("token=", 1)[1].split()[0]

    user = session.scalar(select(User).where(User.email == "dev@acme.vn"))
    assert user is not None
    assert owner.post(f"/api/admin/users/{user.id}/temp-password", json={}).status_code == 200
    res = visitor.post("/api/auth/password/reset",
                       json={"token": token, "password": "Mat-khau-moi-123!"})
    assert res.status_code == 400


# --- Lấy lại email công ty ---

def test_reclaim_not_blocked_by_junk_member(app_factory: Factory, no_fallback: None, ops: None,
                                            session: Session) -> None:
    squatter = app_factory()
    register(squatter, email="ceo@acme.vn", company="Chiếm chỗ")  # gói Teams
    junk = app_factory()
    invite_and_accept(squatter, junk, "rac@khac.vn")
    created = _company(app_factory(), owner_email="ceo@acme.vn")
    assert created["owner"]["email"] == "ceo@acme.vn"

    kept = session.scalar(select(Tenant).where(Tenant.name == "Chiếm chỗ"))
    assert kept is not None  # còn thành viên khác nên giữ workspace, đổi chủ
    owners = session.scalars(select(User.email).join(Membership, Membership.user_id == User.id)
                             .where(Membership.tenant_id == kept.id,
                                    Membership.role == "owner")).all()
    assert owners == ["rac@khac.vn"]


# --- Header và form công khai ---

def test_security_headers_on_api(owner: TestClient) -> None:
    res = owner.get("/api/me")
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_contact_rejects_whitespace_only(app_factory: Factory, no_fallback: None) -> None:
    body = {"topic": "enterprise", "name": "   ", "email": "an@acme.vn",
            "message": "      "}
    assert app_factory().post("/api/contact", json=body).status_code == 422
