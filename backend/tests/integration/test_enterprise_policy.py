"""Enterprise: hợp đồng hết hạn (ân hạn, khoá chờ, gia hạn, thư nhắc), MFA bắt buộc, hạn phiên,
domain công ty xác minh bằng DNS (auth/policy.py, billing/contracts.py, billing/
contract_reminders.py, api/routers/admin_access.py)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, invite_and_accept, register
from test_enterprise_company import NEW_PASSWORD, OPS, _activate, _company
from test_mfa_api import Clock, clock, mfa_key  # noqa: F401  (là fixture)

from explorer.billing.contract_reminders import sweep
from explorer.billing.contracts import GRACE_DAYS, contract_status
from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuthSession, Tenant, TenantContract, TenantPolicy

Factory = Callable[[], TestClient]
KEY = "khoa-operator-dung-cho-test-1234567890"


@pytest.fixture()
def ops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _set_end(operator: TestClient, company_id: str, ends_at: datetime | None) -> Any:
    return operator.put(f"/api/ops/companies/{company_id}/contract", headers=OPS,
                        json={"ends_at": ends_at.isoformat() if ends_at else None})


def _days(n: float) -> datetime:
    return datetime.now(UTC) + timedelta(days=n)


# --- Trạng thái hợp đồng ---

def test_contract_status_boundaries() -> None:
    at = datetime(2026, 12, 1, tzinfo=UTC)

    def state(ends: datetime | None) -> str:
        return contract_status(TenantContract(ends_at=ends) if ends else None, at).state

    assert state(None) == "active"
    assert state(at + timedelta(days=90)) == "active"
    assert state(at + timedelta(days=30)) == "expiring"
    assert state(at + timedelta(days=1)) == "expiring"
    assert state(at - timedelta(seconds=1)) == "grace"
    assert state(at - timedelta(days=GRACE_DAYS - 1)) == "grace"
    assert state(at - timedelta(days=GRACE_DAYS)) == "expired"
    assert contract_status(TenantContract(ends_at=at + timedelta(hours=1)), at).days_left == 1


def test_contract_lifecycle_lock_and_renew(app_factory: Factory, no_fallback: None,
                                           ops: None) -> None:
    operator = app_factory()
    created = _company(operator)
    cid = created["company"]["id"]
    owner = _activate(app_factory, created)
    assert owner.get("/api/me").json()["contract_state"] == "active"

    assert _set_end(operator, cid, _days(10)).json()["contract_state"] == "expiring"
    me = owner.get("/api/me").json()
    assert me["contract_state"] == "expiring" and me["contract_ends_at"]
    assert owner.get("/api/repos").status_code == 200

    # Đã hết hạn nhưng còn ân hạn: vẫn dùng được, có cảnh báo.
    assert _set_end(operator, cid, _days(-3)).json()["contract_state"] == "grace"
    assert owner.get("/api/me").json()["contract_state"] == "grace"
    assert owner.get("/api/repos").status_code == 200

    # Hết ân hạn: khoá chờ; dữ liệu không đổi, chỉ chặn truy cập workspace.
    assert _set_end(operator, cid, _days(-GRACE_DAYS - 1)).json()["contract_state"] == "expired"
    blocked = owner.get("/api/repos")
    assert blocked.status_code == 403 and blocked.json()["detail"] == "contract_expired"
    assert owner.get("/api/admin/users").status_code == 403
    assert owner.get("/api/me").json()["contract_state"] == "expired"  # vẫn thấy lý do

    # Operator gia hạn: mở lại ngay.
    assert _set_end(operator, cid, _days(365)).json()["contract_state"] == "active"
    assert owner.get("/api/repos").status_code == 200

    due = operator.get("/api/ops/companies", params={"within_days": 400}, headers=OPS).json()
    assert [c["id"] for c in due] == [cid]
    assert operator.get("/api/ops/companies", params={"within_days": 30},
                        headers=OPS).json() == []


# --- Thư nhắc ---

def test_contract_reminders_sent_once_per_stage(app_factory: Factory, no_fallback: None,
                                                ops: None, session: Session) -> None:
    operator = app_factory()
    created = _company(operator)
    cid = created["company"]["id"]
    mailer = operator.app.state.mailer  # type: ignore[attr-defined]

    def sent() -> list[str]:
        return [m.kind for m in mailer.outbox if m.kind == "contract_expiring"]

    def run() -> int:
        session.expire_all()
        return sweep(session, mailer, datetime.now(UTC)).sent

    _set_end(operator, cid, _days(60))
    assert run() == 0 and sent() == []  # còn xa: chưa nhắc

    _set_end(operator, cid, _days(20))
    assert run() == 1 and run() == 0  # mốc 30 ngày: gửi đúng một lần
    _set_end(operator, cid, _days(5))
    assert run() == 1 and run() == 0  # mốc 7 ngày
    _set_end(operator, cid, _days(-1))
    assert run() == 1 and run() == 0  # đã hết hạn (còn ân hạn)
    assert len(sent()) == 3
    assert all(m.to == "owner@acme.vn" for m in mailer.outbox if m.kind == "contract_expiring")

    # Gia hạn xoá dấu đã gửi: kỳ hạn mới được nhắc lại.
    _set_end(operator, cid, _days(20))
    assert run() == 1
    contract = session.get(TenantContract, uuid.UUID(cid))
    assert contract is not None and contract.reminder_expired_at is None


# --- MFA bắt buộc ---

def test_company_can_require_mfa(app_factory: Factory, no_fallback: None, ops: None,
                                 mfa_key: None, clock: Clock) -> None:  # noqa: F811
    owner = _activate(app_factory, _company(app_factory()))
    dev = app_factory()
    invite_and_accept(owner, dev, "dev@acme.vn")
    assert owner.get("/api/admin/policy").json()["members_without_mfa"] == 2

    # Người bật chính sách phải đã bật MFA, nếu không chính họ bị chặn và không tắt lại được.
    refused = owner.put("/api/admin/policy", json={"require_mfa": True})
    assert refused.status_code == 409
    setup = owner.post("/api/me/mfa/setup", json={"password": NEW_PASSWORD})
    assert owner.post("/api/me/mfa/enable",
                      json={"code": clock.code(setup.json()["secret"])}).status_code == 200
    clock.tick()
    res = owner.put("/api/admin/policy", json={"require_mfa": True})
    assert res.status_code == 200 and res.json()["require_mfa"] is True
    # Chưa bật MFA thì chưa dùng được workspace, nhưng vẫn thấy lý do và tự thiết lập được.
    blocked = dev.get("/api/repos")
    assert blocked.status_code == 403 and blocked.json()["detail"] == "mfa_setup_required"
    assert dev.get("/api/me").json()["mfa_setup_required"] is True

    setup = dev.post("/api/me/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200, setup.text
    code = clock.code(setup.json()["secret"])
    assert dev.post("/api/me/mfa/enable", json={"code": code}).status_code == 200
    assert dev.get("/api/repos").status_code == 200
    assert dev.get("/api/me").json()["mfa_setup_required"] is False

    assert owner.get("/api/admin/policy").json()["members_without_mfa"] == 0
    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "workspace.policy_changed" in actions


def test_require_mfa_refused_when_server_has_no_mfa(app_factory: Factory, no_fallback: None,
                                                    ops: None,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Máy chủ chưa có MFA_ENCRYPTION_KEY: không ai bật được MFA, nên không cho bật bắt buộc
    (nếu không cả công ty bị khoá, kể cả owner)."""
    monkeypatch.setattr(get_settings(), "mfa_encryption_key", SecretStr(""))
    owner = _activate(app_factory, _company(app_factory()))
    res = owner.put("/api/admin/policy", json={"require_mfa": True})
    assert res.status_code == 400
    assert owner.get("/api/repos").status_code == 200
    # Chính sách đã bật từ lúc máy chủ còn hỗ trợ, rồi khoá bị gỡ: không khoá cả công ty.
    factory =owner.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        tenant = db.scalar(select(Tenant))
        assert tenant is not None
        db.add(TenantPolicy(tenant_id=tenant.id, require_mfa=True))
        db.commit()
    assert owner.get("/api/repos").status_code == 200
    assert owner.get("/api/me").json()["mfa_setup_required"] is False


def test_owner_cannot_downgrade_enterprise(app_factory: Factory, no_fallback: None,
                                           ops: None) -> None:
    """Hạ gói làm mất hợp đồng, khoá hết hạn và chính sách; chỉ Operator đổi được."""
    owner = _activate(app_factory, _company(app_factory()))
    for plan in ("teams", "pro", "starter"):
        res = owner.put("/api/tenant/plan", json={"plan": plan})
        assert res.status_code == 403, plan
    assert owner.get("/api/tenant/plan").json()["plan"] == "enterprise"
    assert owner.put("/api/tenant/plan", json={"plan": "enterprise"}).status_code == 200


# --- Hạn phiên ---

def test_company_session_max_hours(app_factory: Factory, no_fallback: None, ops: None,
                                   session: Session) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    res = owner.put("/api/admin/policy", json={"require_mfa": False, "session_max_hours": 2})
    assert res.status_code == 200 and res.json()["session_max_hours"] == 2
    assert owner.put("/api/admin/policy", json={"session_max_hours": 0}).status_code == 422
    assert owner.get("/api/repos").status_code == 200

    session.execute(update(AuthSession).values(created_at=_days(-0.5)))  # 12 giờ trước
    session.commit()
    expired = owner.get("/api/repos")
    assert expired.status_code == 401
    assert owner.get("/api/me").status_code == 401  # phiên đã bị thu hồi
    revoked = session.scalars(select(AuthSession.revoked_at)).all()
    assert all(r is not None for r in revoked)


# --- Domain công ty ---

def test_domain_verification_by_dns(app_factory: Factory, no_fallback: None, ops: None) -> None:
    operator = app_factory()
    owner = _activate(app_factory, _company(operator))
    assert owner.post("/api/admin/domains", json={"domain": "gmail.com"}).status_code == 400
    added = owner.post("/api/admin/domains", json={"domain": "Acme.COM"})
    assert added.status_code == 201, added.text
    d = added.json()
    assert d["domain"] == "acme.com" and d["verified"] is False
    assert d["txt_name"] == "_cbx-verify.acme.com" and d["txt_value"].startswith("cbx-verify=")

    # Domain chưa xác minh thì chưa cấp được tài khoản.
    assert owner.post("/api/admin/members",
                      json={"email": "a@acme.com"}).status_code == 400
    # Chưa có bản ghi (hoặc sai giá trị): 422.
    records: dict[str, list[str]] = {}
    owner.app.state.dns = lambda name: records.get(name, [])  # type: ignore[attr-defined]
    assert owner.post("/api/admin/domains/acme.com/verify").status_code == 422
    records[d["txt_name"]] = ["cbx-verify=sai-ma", "v=spf1 -all"]
    assert owner.post("/api/admin/domains/acme.com/verify").status_code == 422
    records[d["txt_name"]] = ["v=spf1 -all", d["txt_value"]]
    ok = owner.post("/api/admin/domains/acme.com/verify")
    assert ok.status_code == 200 and ok.json()["verified"] is True
    assert ok.json()["verified_by"] == "dns" and ok.json()["txt_value"] is None

    assert owner.post("/api/admin/members", json={"email": "a@acme.com"}).status_code == 201
    # Còn tài khoản dùng domain thì không xoá được domain.
    assert owner.delete("/api/admin/domains/acme.com").status_code == 409
    assert owner.delete("/api/admin/domains/khong-co.vn").status_code == 404

    # Domain đã xác minh thuộc công ty khác: công ty khác không thêm được.
    other = _activate(app_factory, _company(operator, name="Công ty B", domain="beta.vn",
                                            owner_email="owner@beta.vn"))
    assert other.post("/api/admin/domains", json={"domain": "acme.com"}).status_code == 409
    assert other.post("/api/admin/domains", json={"domain": "acme.vn"}).status_code == 409
    listed = {x["domain"]: x for x in owner.get("/api/admin/domains").json()}
    assert listed["acme.vn"]["verified_by"] == "operator" and listed["acme.com"]["accounts"] == 1
    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "domain.added" in actions and "domain.verified" in actions


def test_policy_and_domains_are_enterprise_admin_only(app_factory: Factory, no_fallback: None,
                                                      ops: None) -> None:
    owner = _activate(app_factory, _company(app_factory()))
    dev = app_factory()
    invite_and_accept(owner, dev, "dev@acme.vn")
    for method, url in (("get", "/api/admin/policy"), ("get", "/api/admin/domains")):
        assert getattr(dev, method)(url).status_code == 403
    teams = app_factory()
    register(teams, email="chu-nha@nhom.vn")  # Teams
    for method, url in (("get", "/api/admin/policy"), ("get", "/api/admin/domains")):
        res = getattr(teams, method)(url)
        assert res.status_code == 403 and res.json()["code"] == "plan_limit"
