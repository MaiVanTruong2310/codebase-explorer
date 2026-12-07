"""Enterprise: các chỗ đã vá sau đợt rà soát (chiếm domain công ty, hạn phiên ở mọi endpoint,
MFA bắt buộc, IP trong nhật ký, mật khẩu tạm, xuất nhật ký, domain có dấu chấm cuối, lọc hợp
đồng sắp hết hạn)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, provision_and_activate, register, register_verified
from test_enterprise_company import NEW_PASSWORD, OPS, _activate, _company, _login
from test_mfa_api import Clock, clock, mfa_key  # noqa: F401  (là fixture)

from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuthSession, Tenant, User

Factory = Callable[[], TestClient]
KEY = "khoa-operator-dung-cho-test-1234567890"


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _audit(c: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = c.get("/api/admin/audit").json()["items"]
    return items


# --- Chiếm email công ty ---

def test_personal_signup_blocked_on_verified_company_domain(app_factory: Factory,
                                                            no_fallback: None,
                                                            ops: None) -> None:
    _company(app_factory())  # acme.vn do Operator xác minh
    visitor = app_factory()
    res = visitor.post("/api/auth/register", json={"company_name": "X", "name": "Kẻ lạ",
                                                   "email": "ceo@ACME.vn", "password": PASSWORD,
                                                   "accept_terms": True})
    assert res.status_code == 400 and "Enterprise" in res.json()["detail"]
    # Domain khác vẫn đăng ký bình thường.
    register(app_factory(), email="ai@khac.vn", plan="starter")


def test_company_reclaims_unverified_squatter(app_factory: Factory, no_fallback: None,
                                              ops: None, session: Session) -> None:
    squatter = app_factory()
    register(squatter, email="ceo@acme.vn", company="Chiếm chỗ", plan="starter")
    created = _company(app_factory(), owner_email="ceo@acme.vn")
    assert created["owner"]["email"] == "ceo@acme.vn"

    user = session.scalar(select(User).where(User.email == "ceo@acme.vn"))
    assert user is not None and user.account_kind == "managed"
    # Workspace riêng của tài khoản chiếm chỗ bị xoá theo; phiên cũ không còn dùng được.
    names = session.scalars(select(Tenant.name)).all()
    assert "Chiếm chỗ" not in names
    assert squatter.get("/api/me").status_code == 401

    owner = _activate(app_factory, created)
    reclaimed = [e for e in _audit(owner) if e["action"] == "domain.account_reclaimed"]
    assert reclaimed and reclaimed[0]["details"]["email"] == "ceo@acme.vn"


def test_company_does_not_reclaim_verified_account(app_factory: Factory, no_fallback: None,
                                                   ops: None) -> None:
    """Người đã chứng minh sở hữu hộp thư giữ tài khoản; Operator phải chọn email khác."""
    register_verified(app_factory(), "ceo@acme.vn")
    res = app_factory().post("/api/ops/companies", headers=OPS, json={
        "name": "Công ty Acme", "domain": "acme.vn", "owner_email": "ceo@acme.vn"})
    assert res.status_code == 409, res.text


# --- Hạn phiên áp cả cho endpoint tài khoản ---

def test_session_max_hours_applies_to_account_endpoints(app_factory: Factory,
                                                        no_fallback: None, ops: None,
                                                        session: Session) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    res = owner.put("/api/admin/policy", json={"require_mfa": False, "session_max_hours": 2})
    assert res.status_code == 200
    session.execute(update(AuthSession).values(
        created_at=datetime.now(UTC) - timedelta(hours=3)))
    session.commit()
    # /api/me/mfa và /api/me chỉ cần tài khoản, không qua workspace: vẫn phải hết hạn.
    assert owner.get("/api/me/mfa").status_code == 401
    assert owner.get("/api/me").status_code == 401


# --- MFA bắt buộc ---

def _require_mfa(owner: TestClient, clock: Clock) -> str:  # noqa: F811
    """Owner bật MFA rồi bắt buộc MFA cho công ty; trả secret TOTP."""
    setup = owner.post("/api/me/mfa/setup", json={"password": NEW_PASSWORD})
    secret: str = setup.json()["secret"]
    assert owner.post("/api/me/mfa/enable", json={"code": clock.code(secret)}).status_code == 200
    clock.tick()
    assert owner.put("/api/admin/policy", json={"require_mfa": True}).status_code == 200
    return secret


def test_mfa_cannot_be_disabled_while_company_requires_it(
        app_factory: Factory, no_fallback: None, ops: None, mfa_key: None,  # noqa: F811
        clock: Clock) -> None:  # noqa: F811
    owner = _activate(app_factory, _company(app_factory()))
    secret = _require_mfa(owner, clock)
    clock.tick()
    res = owner.post("/api/me/mfa/disable",
                     json={"password": NEW_PASSWORD, "code": clock.code(secret)})
    assert res.status_code == 409 and res.json()["detail"] == "mfa_required_by_company"
    assert owner.get("/api/me/mfa").json()["enabled"] is True
    # Sự kiện bảo mật của tài khoản managed nằm trong nhật ký công ty.
    assert "account.mfa_enabled" in [e["action"] for e in _audit(owner)]


def test_session_without_second_factor_is_revoked(
        app_factory: Factory, no_fallback: None, ops: None, mfa_key: None,  # noqa: F811
        clock: Clock, session: Session) -> None:  # noqa: F811
    """Phiên tạo trước khi bật MFA (chưa qua bước 2) không dùng được workspace khi công ty bắt
    buộc MFA, kể cả khi tài khoản đã bật MFA."""
    owner = _activate(app_factory, _company(app_factory()))
    _require_mfa(owner, clock)
    assert owner.get("/api/repos").status_code == 200
    session.execute(update(AuthSession).values(mfa_verified_at=None))
    session.commit()
    assert owner.get("/api/repos").status_code == 401
    assert owner.get("/api/me").status_code == 401  # phiên đã bị thu hồi


# --- IP trong nhật ký ---

def test_admin_does_not_see_owner_or_operator_ip(app_factory: Factory, no_fallback: None,
                                                 ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    admin = app_factory()
    provision_and_activate(owner, admin, "admin@acme.vn", role="admin")
    assert owner.patch("/api/workspace", json={"name": "Acme mới"}).status_code == 200
    assert admin.patch("/api/workspace", json={"name": "Acme mới nữa"}).status_code == 200

    def renames(viewer: TestClient) -> dict[str, Any]:
        return {e["actor"]["email"]: e["ip"] for e in _audit(viewer)
                if e["action"] == "workspace.renamed"}

    assert all(renames(owner).values())  # owner thấy IP của mọi người
    seen_by_admin = renames(admin)
    assert seen_by_admin["owner@acme.vn"] is None and seen_by_admin["admin@acme.vn"]
    for viewer in (owner, admin):
        platform = [e for e in _audit(viewer) if e["action"].startswith("platform.")]
        assert platform and all(e["ip"] is None for e in platform)

    rows = admin.get("/api/admin/audit/export", params={"format": "json"}).json()["items"]
    hidden = [r for r in rows
              if r["action"].startswith("platform.") or r["actor"] == "owner@acme.vn"]
    assert hidden and all(r["ip"] is None for r in hidden)
    assert any(r["ip"] for r in rows if r["actor"] == "admin@acme.vn")


def test_export_accepts_naive_since(app_factory: Factory, no_fallback: None, ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    res = owner.get("/api/admin/audit/export",
                    params={"format": "json", "since": "2020-01-01T00:00:00"})
    assert res.status_code == 200, res.text
    future = owner.get("/api/admin/audit/export",
                       params={"format": "csv", "since": "2999-01-01T00:00:00"})
    assert future.status_code == 200 and len(future.text.strip().splitlines()) == 1  # tiêu đề


# --- Mật khẩu tạm ---

def test_temp_password_account_cannot_use_forgot_password(app_factory: Factory,
                                                          no_fallback: None,
                                                          ops: None) -> None:
    operator = app_factory()
    _company(operator)
    visitor = app_factory()
    assert visitor.post("/api/auth/password/forgot",
                        json={"email": "owner@acme.vn"}).status_code == 202
    mailer = visitor.app.state.mailer  # type: ignore[attr-defined]
    assert not [m for m in mailer.outbox if m.kind == "reset_password"]


def test_expired_temp_password_cannot_be_changed(app_factory: Factory, no_fallback: None,
                                                 ops: None, session: Session) -> None:
    created = _company(app_factory())
    owner = app_factory()
    temp = created["owner"]["temp_password"]
    assert _login(owner, "owner@acme.vn", temp).status_code == 200
    session.execute(update(User).where(User.email == "owner@acme.vn")
                    .values(temp_password_expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    session.commit()
    res = owner.post("/api/me/password", json={"current_password": temp,
                                               "new_password": NEW_PASSWORD})
    assert res.status_code == 403 and res.json()["detail"] == "temp_password_expired"


# --- Domain và danh sách công ty ---

def test_domain_path_with_trailing_dot(app_factory: Factory, no_fallback: None,
                                       ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    # `acme.vn.` là `acme.vn`: tìm thấy, nhưng còn tài khoản dùng domain nên không xoá được.
    assert owner.delete("/api/admin/domains/acme.vn.").status_code == 409


def test_within_days_filters_before_limit(app_factory: Factory, no_fallback: None,
                                          ops: None) -> None:
    operator = app_factory()
    soon = _company(operator)["company"]["id"]
    later = _company(operator, name="Công ty B", domain="beta.vn",
                     owner_email="owner@beta.vn")["company"]["id"]
    for cid, days in ((soon, 10), (later, 300)):
        ends = (datetime.now(UTC) + timedelta(days=days)).isoformat()
        assert operator.put(f"/api/ops/companies/{cid}/contract", headers=OPS,
                            json={"ends_at": ends}).status_code == 200
    due = operator.get("/api/ops/companies", params={"within_days": 30}, headers=OPS).json()
    assert [c["id"] for c in due] == [soon]
    # Hạn không ghi múi giờ hiểu là UTC, không lỗi.
    naive = operator.put(f"/api/ops/companies/{later}/contract", headers=OPS,
                         json={"ends_at": "2030-01-01T00:00:00"})
    assert naive.status_code == 200, naive.text
