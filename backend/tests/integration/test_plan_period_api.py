"""Kỳ hạn gói: ngày đăng ký, hết hạn, gia hạn, tự về Starter khi quá hạn
(billing/period.py, billing/plan_requests.py, api/deps.py::get_principal)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_auth_api import register

from explorer.billing import period
from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent, Tenant

KEY = "khoa-operator-dung-cho-test-1234567890"
OPS = {"X-Ops-Key": KEY}


@pytest.fixture()
def billing(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "ops_key_sha256", hash_key(KEY))
    monkeypatch.setattr(s, "billing_bank_bin", "970415")
    monkeypatch.setattr(s, "billing_account_no", "113366668888")


def _ts(value: str | None) -> datetime:
    assert value is not None
    return datetime.fromisoformat(value)


def _plan(c: TestClient) -> dict[str, Any]:
    out: dict[str, Any] = c.get("/api/tenant/plan").json()
    return out


def _buy(owner: TestClient, ops: TestClient, **body: Any) -> dict[str, Any]:
    """Tạo yêu cầu rồi Operator duyệt; trả bản ghi yêu cầu sau khi duyệt."""
    res = owner.post("/api/tenant/plan-requests", json=body)
    assert res.status_code == 201, res.text
    done = ops.post(f"/api/ops/plan-requests/{res.json()['id']}/approve", headers=OPS, json={})
    assert done.status_code == 200, done.text
    out: dict[str, Any] = done.json()
    return out


def _set_expiry(c: TestClient, when: datetime) -> None:
    tenant_id = c.get("/api/me").json()["tenant_id"]
    factory = c.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        tenant = db.get(Tenant, uuid.UUID(tenant_id))
        assert tenant is not None
        tenant.plan_expires_at = when
        db.commit()


def test_starter_has_no_period(app_factory: Callable[[], TestClient],
                               no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    plan = _plan(owner)
    assert plan["plan"] == "starter" and plan["plan_expires_at"] is None
    assert plan["plan_started_at"] is None and plan["renewable"] is False
    assert plan["workspace_created_at"] is not None


def test_upgrade_then_renew_extends_from_expiry(app_factory: Callable[[], TestClient],
                                                no_fallback: None, billing: None,
                                                session: Session) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()

    before = datetime.now(UTC)
    first = _buy(owner, ops, plan="pro", cycle="monthly")
    assert first["kind"] == "upgrade"
    plan = _plan(owner)
    started, expires = _ts(plan["plan_started_at"]), _ts(plan["plan_expires_at"])
    assert plan["plan"] == "pro" and plan["renewable"] is True
    assert plan["plan_cycle"] == "monthly" and before <= started <= datetime.now(UTC)
    assert expires == period.add_months(_ts(first["period_start"]), 1)
    assert _ts(first["period_end"]) == expires
    assert _ts(plan["renew_by"]) == expires + timedelta(days=period.GRACE_DAYS)

    # Gia hạn cùng gói: kỳ mới nối tiếp ngày hết hạn, ngày đăng ký giữ nguyên.
    renew = _buy(owner, ops, plan="pro", cycle="annual")
    assert renew["kind"] == "renewal" and renew["amount_vnd"] == 312_000 * 12
    assert _ts(renew["period_start"]) == expires
    plan = _plan(owner)
    assert _ts(plan["plan_expires_at"]) == period.add_months(expires, 12)
    assert _ts(plan["plan_started_at"]) == started and plan["plan_cycle"] == "annual"

    # Gia hạn không ghi "đổi gói".
    changed = session.scalar(select(func.count()).select_from(AuditEvent)
                             .where(AuditEvent.action == "workspace.plan_changed"))
    assert changed == 1
    history = owner.get("/api/tenant/plan-requests").json()
    assert [h["kind"] for h in history] == ["renewal", "upgrade"]


def test_upgrade_mid_period_starts_new_period(app_factory: Callable[[], TestClient],
                                              no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="pro", cycle="annual")
    teams = _buy(owner, ops, plan="teams", cycle="monthly", seats=5)
    assert teams["kind"] == "upgrade"
    plan = _plan(owner)
    assert plan["plan"] == "teams" and plan["plan_seats"] == 5
    # Kỳ Teams bắt đầu lúc duyệt, không nối tiếp kỳ năm của Pro.
    assert _ts(plan["plan_expires_at"]) == period.add_months(_ts(teams["period_start"]), 1)
    assert _ts(plan["plan_started_at"]) == _ts(teams["period_start"])


def test_grace_then_expire_to_starter(app_factory: Callable[[], TestClient],
                                      no_fallback: None, billing: None,
                                      session: Session) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="pro")

    # Hết hạn hôm qua: còn trong thời gian ân hạn, vẫn là Pro.
    expired = datetime.now(UTC) - timedelta(days=1)
    _set_expiry(owner, expired)
    assert _plan(owner)["plan"] == "pro"
    # Gia hạn trong thời gian ân hạn: nối tiếp ngày hết hạn cũ.
    renew = _buy(owner, ops, plan="pro")
    assert _ts(renew["period_start"]) == expired

    # Quá hạn chót gia hạn: request kế tiếp đưa workspace về Starter.
    _set_expiry(owner, datetime.now(UTC) - timedelta(days=period.GRACE_DAYS, hours=1))
    plan = _plan(owner)
    assert plan["plan"] == "starter" and plan["plan_expires_at"] is None
    assert plan["plan_started_at"] is None and plan["plan_cycle"] is None
    assert session.scalars(select(AuditEvent.action)
                           .where(AuditEvent.action == "workspace.plan_expired")).all() \
        == ["workspace.plan_expired"]
    # Sau khi về Starter, mua lại là nâng gói mới, kỳ bắt đầu lúc duyệt.
    again = _buy(owner, ops, plan="pro")
    assert again["kind"] == "upgrade" and _ts(again["period_start"]) > expired


def test_expire_all_sweeps_idle_workspaces(app_factory: Callable[[], TestClient],
                                           no_fallback: None, billing: None,
                                           session: Session) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    other = app_factory()
    register(other, email="boss@other.vn", company="Công ty khác", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="pro")
    _buy(other, ops, plan="pro")
    _set_expiry(owner, datetime.now(UTC) - timedelta(days=period.GRACE_DAYS + 1))

    # Lệnh quét (cli expire-plans) không cần request của workspace.
    ids = period.expire_all(session)
    session.commit()
    assert len(ids) == 1
    plans = {t.id: t.plan for t in session.scalars(select(Tenant))}
    assert plans[ids[0]] == "starter"
    assert sorted(plans.values()) == ["pro", "starter"]
    assert period.expire_all(session) == []


def test_downgrade_to_starter_clears_period(app_factory: Callable[[], TestClient],
                                            no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="teams", seats=4)
    # Teams xuống Pro: giữ ngày hết hạn đã trả.
    expires = _plan(owner)["plan_expires_at"]
    res = owner.put("/api/tenant/plan", json={"plan": "pro"})
    assert res.status_code == 200 and res.json()["plan_expires_at"] == expires
    assert res.json()["plan_seats"] == 1
    res = owner.put("/api/tenant/plan", json={"plan": "starter"})
    assert res.status_code == 200 and res.json()["plan_expires_at"] is None
