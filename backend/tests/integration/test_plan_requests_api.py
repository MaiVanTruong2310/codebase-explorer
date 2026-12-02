"""Nâng gói qua chuyển khoản VietQR, chỉ Operator duyệt mới đổi gói
(billing/plan_requests.py, api/routers/tenant.py, api/routers/ops.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import force_plan, invite_and_accept, register

from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent

KEY = "khoa-operator-dung-cho-test-1234567890"
OPS = {"X-Ops-Key": KEY}


@pytest.fixture()
def billing(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "ops_key_sha256", hash_key(KEY))
    monkeypatch.setattr(s, "billing_bank_bin", "970415")
    monkeypatch.setattr(s, "billing_account_no", "113366668888")
    monkeypatch.setattr(s, "billing_account_name", "CONG TY TEST")
    monkeypatch.setattr(s, "billing_bank_name", "VietinBank")


def _plan(c: TestClient) -> str:
    plan: str = c.get("/api/tenant/plan").json()["plan"]
    return plan


def _request(c: TestClient, **body: Any) -> dict[str, Any]:
    res = c.post("/api/tenant/plan-requests", json=body)
    assert res.status_code == 201, res.text
    out: dict[str, Any] = res.json()
    return out


def test_owner_cannot_upgrade_directly(app_factory: Callable[[], TestClient],
                                       no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    for plan in ("pro", "teams", "enterprise"):
        res = owner.put("/api/tenant/plan", json={"plan": plan})
        assert res.status_code == 402, res.text
    assert _plan(owner) == "starter"


def test_request_then_operator_approves(app_factory: Callable[[], TestClient],
                                        no_fallback: None, billing: None,
                                        session: Session) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    req = _request(owner, plan="pro", cycle="annual")
    assert req["status"] == "pending" and req["amount_vnd"] == 312_000 * 12
    pay = req["payment"]
    assert pay["account_no"] == "113366668888" and pay["memo"] == req["reference"]
    assert pay["amount_vnd"] == req["amount_vnd"]
    assert req["reference"] in pay["qr_payload"] and pay["qr_svg"].startswith("data:image/svg")
    # Tạo yêu cầu không đổi gói.
    assert _plan(owner) == "starter"
    # Chỉ một yêu cầu đang chờ.
    again = owner.post("/api/tenant/plan-requests", json={"plan": "teams"})
    assert again.status_code == 409 and again.json()["code"] == "request_pending"

    operator = app_factory()
    assert operator.get("/api/ops/plan-requests").status_code == 401  # thiếu khoá
    pending = operator.get("/api/ops/plan-requests", headers=OPS).json()
    assert [p["reference"] for p in pending] == [req["reference"]]
    assert pending[0]["tenant_name"] == "Acme Việt Nam"
    assert pending[0]["requested_by_email"] == "owner@acme.vn"

    done = operator.post(f"/api/ops/plan-requests/{req['id']}/approve", headers=OPS,
                         json={"note": "đã nhận tiền"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "approved" and done.json()["tenant_plan"] == "pro"
    assert _plan(owner) == "pro"
    # Duyệt lần hai không đổi gì.
    twice = operator.post(f"/api/ops/plan-requests/{req['id']}/approve", headers=OPS, json={})
    assert twice.status_code == 409
    assert operator.get("/api/ops/plan-requests", headers=OPS).json() == []

    actions = set(session.scalars(select(AuditEvent.action)))
    assert {"billing.plan_requested", "billing.plan_request_approved",
            "workspace.plan_changed"} <= actions
    history = owner.get("/api/tenant/plan-requests").json()
    assert history[0]["status"] == "approved" and history[0]["payment"] is None


def test_reject_and_cancel_keep_plan(app_factory: Callable[[], TestClient],
                                     no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    operator = app_factory()
    first = _request(owner, plan="teams", seats=1)
    # Teams tính tiền tối thiểu 2 seat.
    assert first["seats"] == 2 and first["amount_vnd"] == 690_000 * 2
    res = operator.post(f"/api/ops/plan-requests/{first['id']}/reject", headers=OPS,
                        json={"note": "chưa thấy tiền"})
    assert res.status_code == 200 and res.json()["status"] == "rejected"
    assert _plan(owner) == "starter"

    second = _request(owner, plan="pro")
    cancelled = owner.post(f"/api/tenant/plan-requests/{second['id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    late = operator.post(f"/api/ops/plan-requests/{second['id']}/approve", headers=OPS, json={})
    assert late.status_code == 409
    assert _plan(owner) == "starter"


def test_invalid_requests(app_factory: Callable[[], TestClient], no_fallback: None,
                          billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="pro")
    force_plan(owner, "teams")
    lower = owner.post("/api/tenant/plan-requests", json={"plan": "pro"})
    assert lower.status_code == 400 and lower.json()["code"] == "not_an_upgrade"
    force_plan(owner, "pro")
    ent = owner.post("/api/tenant/plan-requests", json={"plan": "enterprise"})
    assert ent.status_code == 400 and ent.json()["code"] == "plan_not_purchasable"
    # Hạ gói vẫn tự làm được, và huỷ yêu cầu nâng gói đang chờ.
    req = _request(owner, plan="teams", seats=3)
    assert owner.put("/api/tenant/plan", json={"plan": "starter"}).status_code == 200
    history = owner.get("/api/tenant/plan-requests").json()
    assert [h["id"] for h in history] == [req["id"]] and history[0]["status"] == "cancelled"


def test_only_owner_and_own_workspace(app_factory: Callable[[], TestClient],
                                      no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    member = app_factory()
    invite_and_accept(owner, member, "dev@acme.vn")
    force_plan(owner, "starter")
    assert member.post("/api/tenant/plan-requests", json={"plan": "pro"}).status_code == 403
    req = _request(owner, plan="pro")

    other = app_factory()
    register(other, email="boss@other.vn", company="Công ty khác", plan="starter")
    res = other.post(f"/api/tenant/plan-requests/{req['id']}/cancel")
    assert res.status_code == 404 and res.json()["detail"] == "không tìm thấy"
    assert other.get("/api/tenant/plan-requests").json() == []


def test_billing_not_configured(app_factory: Callable[[], TestClient], no_fallback: None,
                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "billing_bank_bin", "")
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    res = owner.post("/api/tenant/plan-requests", json={"plan": "pro"})
    assert res.status_code == 503 and res.json()["code"] == "billing_unavailable"
    assert owner.get("/api/tenant/billing").json() == {"available": False}


def test_operator_sets_payee_then_qr_appears(app_factory: Callable[[], TestClient],
                                             no_fallback: None, session: Session,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """Chưa có biến môi trường BILLING_*: Operator nhập tài khoản ở /ops là tạo được mã QR."""
    s = get_settings()
    monkeypatch.setattr(s, "ops_key_sha256", hash_key(KEY))
    monkeypatch.setattr(s, "billing_bank_bin", "")
    monkeypatch.setattr(s, "billing_account_no", "")
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()

    got = ops.get("/api/ops/billing-payee", headers=OPS).json()
    assert got["configured"] is False and got["source"] is None
    assert got["env_configured"] is False
    assert owner.get("/api/tenant/billing").json() == {"available": False}

    bad = ops.put("/api/ops/billing-payee", headers=OPS,
                  json={"bank_bin": "97043A", "account_no": "0011002233"})
    assert bad.status_code in (400, 422), bad.text
    bad = ops.put("/api/ops/billing-payee", headers=OPS,
                  json={"bank_bin": "970436", "account_no": "12-34"})
    assert bad.status_code in (400, 422), bad.text
    # Không có khoá Operator thì không đổi được.
    assert owner.put("/api/ops/billing-payee",
                     json={"bank_bin": "970436", "account_no": "0011002233"}).status_code == 401

    res = ops.put("/api/ops/billing-payee", headers=OPS,
                  json={"bank_bin": "970436", "account_no": "0011 0022 33",
                        "bank_name": " Vietcombank ", "account_name": "CONG TY  TEST"})
    assert res.status_code == 200, res.text
    saved = res.json()
    assert saved["configured"] is True and saved["source"] == "settings"
    assert saved["account_no"] == "0011002233" and saved["bank_name"] == "Vietcombank"
    assert saved["account_name"] == "CONG TY TEST"
    assert owner.get("/api/tenant/billing").json() == {"available": True}

    req = _request(owner, plan="pro")
    pay = req["payment"]
    assert pay is not None and pay["bank_bin"] == "970436"
    assert pay["account_no"] == "0011002233" and pay["memo"] == req["reference"]
    assert pay["qr_svg"].startswith("data:image/svg+xml")

    # Nhật ký chỉ ghi 4 số cuối của số tài khoản.
    details = session.scalars(select(AuditEvent.details).where(
        AuditEvent.action == "platform.billing_payee_updated")).one()
    assert details["account"] == "******2233"

    # Xoá bản trong DB, không có biến môi trường: ngừng tạo QR, yêu cầu đang chờ vẫn liệt kê.
    cleared = ops.delete("/api/ops/billing-payee", headers=OPS).json()
    assert cleared["configured"] is False
    assert owner.get("/api/tenant/billing").json() == {"available": False}
    rows = owner.get("/api/tenant/plan-requests").json()
    assert len(rows) == 1 and rows[0]["payment"] is None


def test_settings_payee_overrides_env(app_factory: Callable[[], TestClient],
                                      no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    got = ops.get("/api/ops/billing-payee", headers=OPS).json()
    assert got["source"] == "env" and got["account_no"] == "113366668888"

    ops.put("/api/ops/billing-payee", headers=OPS,
            json={"bank_bin": "970436", "account_no": "0011002233"})
    assert _request(owner, plan="pro")["payment"]["account_no"] == "0011002233"

    back = ops.delete("/api/ops/billing-payee", headers=OPS).json()
    assert back["source"] == "env" and back["account_no"] == "113366668888"


def test_approve_refuses_request_that_would_downgrade(
        app_factory: Callable[[], TestClient], no_fallback: None, billing: None) -> None:
    """Workspace đã lên gói cao hơn từ lúc tạo yêu cầu: duyệt yêu cầu cũ sẽ hạ gói nên bị chặn
    (409), gói giữ nguyên."""
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    req = _request(owner, plan="pro", cycle="annual")
    force_plan(owner, "teams")
    operator = app_factory()
    res = operator.post(f"/api/ops/plan-requests/{req['id']}/approve", headers=OPS, json={})
    assert res.status_code == 409 and res.json()["code"] == "plan_outdated", res.text
    assert _plan(owner) == "teams"

