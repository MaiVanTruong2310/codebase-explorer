"""Công ty Enterprise do Operator cấp: yêu cầu tư vấn, tạo công ty + owner managed với mật khẩu
tạm, hạn mức theo hợp đồng, cấp lại owner (api/routers/ops_companies.py, contact.py,
auth/managed.py, billing/contracts.py)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import register, register_verified

from explorer.auth.workspaces import WorkspaceError, add_member
from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent, Tenant, User

KEY = "khoa-operator-dung-cho-test-1234567890"
OPS = {"X-Ops-Key": KEY}
NEW_PASSWORD = "mat-khau-moi-rat-dai-2"

Factory = Callable[[], TestClient]


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _company(c: TestClient, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"name": "Công ty Acme", "domain": "acme.vn",
                            "owner_email": "owner@acme.vn", "owner_name": "Chủ công ty"}
    body.update(over)
    res = c.post("/api/ops/companies", json=body, headers=OPS)
    assert res.status_code == 201, res.text
    out: dict[str, Any] = res.json()
    return out


def _login(c: TestClient, email: str, password: str) -> Any:
    return c.post("/api/auth/login", json={"email": email, "password": password})


def _activate(app_factory: Factory, created: dict[str, Any]) -> TestClient:
    """Owner đăng nhập bằng mật khẩu tạm rồi đổi mật khẩu."""
    owner = app_factory()
    cred = created["owner"]
    assert _login(owner, cred["email"], cred["temp_password"]).status_code == 200
    res = owner.post("/api/me/password", json={"current_password": cred["temp_password"],
                                               "new_password": NEW_PASSWORD})
    assert res.status_code == 204, res.text
    return owner


# --- Yêu cầu tư vấn ---

def test_contact_lead_flow(app_factory: Factory, no_fallback: None, ops: None) -> None:
    visitor = app_factory()
    body = {"topic": "enterprise", "name": "Nguyễn An", "email": "an@acme.vn",
            "company": "Acme", "size": "5 - 20 repo", "message": "Cần tư vấn gói Enterprise."}
    assert visitor.post("/api/contact", json=body).status_code == 201
    assert visitor.post("/api/contact", json={**body, "email": "khong-phai-email"}
                        ).status_code == 400
    assert visitor.post("/api/contact", json={**body, "message": "x"}).status_code == 422

    operator = app_factory()
    assert operator.get("/api/ops/leads").status_code == 401  # thiếu khoá Operator
    leads = operator.get("/api/ops/leads", headers=OPS).json()
    assert [x["email"] for x in leads] == ["an@acme.vn"] and leads[0]["status"] == "new"
    patched = operator.patch(f"/api/ops/leads/{leads[0]['id']}", headers=OPS,
                             json={"status": "contacted", "operator_note": "Đã gọi"})
    assert patched.status_code == 200 and patched.json()["status"] == "contacted"
    assert operator.get("/api/ops/leads", headers=OPS).json() == []  # mặc định chỉ lead mới
    assert len(operator.get("/api/ops/leads?status=all", headers=OPS).json()) == 1


# --- Tạo công ty và owner managed ---

def test_provision_company_and_owner_must_change_password(
        app_factory: Factory, no_fallback: None, ops: None, session: Session) -> None:
    operator = app_factory()
    assert operator.post("/api/ops/companies", json={}).status_code in (401, 422)
    created = _company(operator, seat_limit=5, max_files=10_000)
    company, cred = created["company"], created["owner"]
    assert company["plan"] == "enterprise" and company["domains"] == ["acme.vn"]
    assert company["owners"] == ["owner@acme.vn"] and company["seat_limit"] == 5
    assert len(cred["temp_password"]) == 14 and cred["temp_password"].count("-") == 2

    # Mật khẩu tạm chỉ trả một lần và không nằm trong DB dưới dạng đọc được.
    listed = operator.get("/api/ops/companies", headers=OPS).json()
    assert cred["temp_password"] not in str(listed)
    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None and user.account_kind == "managed"
    assert user.password_hash is not None and cred["temp_password"] not in user.password_hash

    owner = app_factory()
    res = _login(owner, "owner@acme.vn", cred["temp_password"])
    assert res.status_code == 200, res.text
    me = res.json()
    assert me["role"] == "owner" and me["plan"] == "enterprise"
    assert me["account_kind"] == "managed" and me["must_change_password"] is True
    # Chưa đổi mật khẩu thì chưa dùng được workspace.
    blocked = owner.get("/api/repos")
    assert blocked.status_code == 403 and blocked.json()["detail"] == "password_change_required"
    # Mật khẩu mới phải khác mật khẩu tạm.
    same = owner.post("/api/me/password", json={"current_password": cred["temp_password"],
                                                "new_password": cred["temp_password"]})
    assert same.status_code == 400
    res = owner.post("/api/me/password", json={"current_password": cred["temp_password"],
                                               "new_password": NEW_PASSWORD})
    assert res.status_code == 204
    assert owner.get("/api/repos").status_code == 200
    assert owner.get("/api/me").json()["must_change_password"] is False

    # Công ty thấy Operator đã tạo công ty trong nhật ký của mình.
    events = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "platform.tenant_provisioned" in events


def test_provision_validation_rolls_back(app_factory: Factory, no_fallback: None, ops: None,
                                         session: Session) -> None:
    operator = app_factory()

    def post(**over: Any) -> Any:
        body = {"name": "Công ty Acme", "domain": "acme.vn", "owner_email": "owner@acme.vn"}
        body.update(over)
        return operator.post("/api/ops/companies", json=body, headers=OPS)

    assert post(domain="gmail.com", owner_email="a@gmail.com").status_code == 400
    assert post(domain="khong-hop-le").status_code == 400
    assert post(owner_email="owner@khac.vn").status_code == 400  # email ngoài domain công ty
    # Tài khoản cá nhân có sẵn, đã xác minh email (chưa xác minh thì bị thu hồi, xem
    # test_enterprise_hardening.py).
    register_verified(app_factory(), "owner@acme.vn")
    assert post().status_code == 409  # không chuyển tài khoản cá nhân thành managed
    # Lỗi thì không tạo gì: chỉ còn workspace của tài khoản cá nhân.
    assert session.scalars(select(Tenant.plan)).all() == ["teams"]

    assert post(owner_email="boss@acme.vn").status_code == 201
    assert post(owner_email="boss2@acme.vn", name="Khác").status_code == 409  # domain đã có chủ


# --- Tài khoản managed bị khoá vào công ty ---

def test_managed_account_is_locked_to_company(app_factory: Factory, no_fallback: None, ops: None,
                                              session: Session) -> None:
    created = _company(app_factory())
    owner = _activate(app_factory, created)
    assert owner.post("/api/workspaces", json={"name": "Việc riêng"}).status_code == 400
    assert owner.post("/api/workspace/leave").status_code == 403

    # Chốt chặn ở tầng dữ liệu: không thêm được vào workspace khác.
    other = Tenant(slug="khac", name="Khác")
    session.add(other)
    session.flush()
    managed_user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert managed_user is not None
    with pytest.raises(WorkspaceError):
        add_member(session, other.id, managed_user, "developer")


# --- Hạn mức theo hợp đồng ---

def test_contract_seat_limit_applies(app_factory: Factory, no_fallback: None, ops: None) -> None:
    operator = app_factory()
    created = _company(operator, seat_limit=2, repo_limit=3)
    owner = _activate(app_factory, created)
    plan = owner.get("/api/tenant/plan").json()
    assert plan["max_members"] == 2 and plan["max_repos"] == 3 and plan["seats_used"] == 1

    assert owner.post("/api/admin/members", json={"email": "a@acme.vn"}).status_code == 201
    blocked = owner.post("/api/admin/members", json={"email": "b@acme.vn"})
    assert blocked.status_code == 403 and blocked.json()["code"] == "plan_limit"

    company_id = created["company"]["id"]
    res = operator.put(f"/api/ops/companies/{company_id}/contract", headers=OPS,
                       json={"seat_limit": 3})
    assert res.status_code == 200 and res.json()["seat_limit"] == 3
    assert owner.get("/api/tenant/plan").json()["max_members"] == 3
    assert owner.post("/api/admin/members", json={"email": "b@acme.vn"}).status_code == 201
    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "platform.contract_updated" in actions


def test_contract_limits_ignored_for_other_plans(app_factory: Factory, no_fallback: None,
                                                 ops: None) -> None:
    owner = app_factory()
    register(owner, email="solo@acme.vn", plan="starter")
    assert owner.get("/api/tenant/plan").json()["max_members"] == 1
    assert app_factory().get("/api/ops/companies", headers=OPS).json() == []


# --- Mật khẩu tạm hết hạn và cấp lại owner ---

def test_expired_temp_password_and_owner_reissue(app_factory: Factory, no_fallback: None,
                                                 ops: None, session: Session) -> None:
    operator = app_factory()
    created = _company(operator, temp_password_ttl_hours=1)
    cred = created["owner"]
    company_id = created["company"]["id"]
    assert datetime.fromisoformat(cred["expires_at"]) < datetime.now(UTC) + timedelta(hours=2)

    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None
    user.temp_password_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    res = _login(app_factory(), "owner@acme.vn", cred["temp_password"])
    assert res.status_code == 403 and res.json()["detail"] == "temp_password_expired"
    # Mật khẩu sai vẫn là 401 chung, không lộ gì.
    assert _login(app_factory(), "owner@acme.vn", "sai-mat-khau-1").status_code == 401

    url = f"/api/ops/companies/{company_id}/owners"
    assert operator.post(url, headers=OPS, json={"email": "owner@acme.vn",
                                                 "reason": "ngắn"}).status_code == 422
    # Email ngoài domain công ty, hoặc tài khoản cá nhân: từ chối.
    assert operator.post(url, headers=OPS, json={
        "email": "x@khac.vn", "reason": "Đã xác minh với người ký hợp đồng"}).status_code == 400
    # Tài khoản cá nhân đã xác minh email (tạo trước khi công ty xác minh domain; sau đó thì
    # không đăng ký được nữa).
    session.add(User(email="ca-nhan@acme.vn", email_verified_at=datetime.now(UTC)))
    session.commit()
    assert operator.post(url, headers=OPS, json={
        "email": "ca-nhan@acme.vn",
        "reason": "Đã xác minh với người ký hợp đồng"}).status_code == 409

    reissued = operator.post(url, headers=OPS, json={
        "email": "owner@acme.vn", "reason": "Đã xác minh với người ký hợp đồng"})
    assert reissued.status_code == 200, reissued.text
    new_password = reissued.json()["temp_password"]
    assert new_password != cred["temp_password"]
    assert _login(app_factory(), "owner@acme.vn", cred["temp_password"]).status_code == 401
    ok = _login(app_factory(), "owner@acme.vn", new_password)
    assert ok.status_code == 200 and ok.json()["must_change_password"] is True

    # Cấp owner mới bằng email chưa có tài khoản.
    second = operator.post(url, headers=OPS, json={
        "email": "ke-toan@acme.vn", "name": "Kế toán",
        "reason": "Owner cũ nghỉ việc, đã xác nhận với giám đốc"})
    assert second.status_code == 200
    company = operator.get(f"/api/ops/companies/{company_id}", headers=OPS).json()
    assert company["owners"] == ["ke-toan@acme.vn", "owner@acme.vn"]
    audit = session.scalars(select(AuditEvent.action)
                            .where(AuditEvent.action == "platform.owner_reissued")).all()
    assert len(audit) == 2
