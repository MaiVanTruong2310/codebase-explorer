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
from test_auth_api import PASSWORD, register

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


def _invite(owner: TestClient, email: str) -> Any:
    return owner.post("/api/admin/invites", json={"email": email, "role": "developer"})


def test_teams_seats_are_enforced(app_factory: Callable[[], TestClient],
                                  no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="teams", cycle="annual", seats=3)
    plan = _plan(owner)
    assert plan["max_members"] == 3 and plan["seats_used"] == 1

    # Hạn mức là số seat đã trả, không phải trần 500.
    assert _invite(owner, "a@acme.vn").status_code == 201
    assert _invite(owner, "b@acme.vn").status_code == 201
    res = _invite(owner, "c@acme.vn")
    assert res.status_code == 403, res.text

    # Gia hạn không được ít seat hơn số đang dùng, cũng không giảm seat khi gói còn hạn.
    res = owner.post("/api/tenant/plan-requests",
                     json={"plan": "teams", "cycle": "monthly", "seats": 2})
    assert res.status_code == 400 and res.json()["code"] == "seats_below_usage", res.text
    tenant_id = owner.get("/api/me").json()["tenant_id"]
    factory = owner.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        tenant = db.get(Tenant, uuid.UUID(tenant_id))
        assert tenant is not None
        tenant.plan_seats = 10  # giả lập kỳ đã trả nhiều seat hơn số đang dùng
        db.commit()
    res = owner.post("/api/tenant/plan-requests",
                     json={"plan": "teams", "cycle": "monthly", "seats": 5})
    assert res.status_code == 400 and res.json()["code"] == "seats_below_paid", res.text

    # Thêm seat giữa kỳ năm bằng gói tháng: kỳ mới (bắt đầu lúc duyệt) sẽ kết thúc trước ngày
    # hết hạn đã trả, nên bị chặn.
    expires = _ts(_plan(owner)["plan_expires_at"])
    res = owner.post("/api/tenant/plan-requests",
                     json={"plan": "teams", "cycle": "monthly", "seats": 20})
    assert res.status_code == 400 and res.json()["code"] == "cycle_shortens_period", res.text

    # Thêm seat bằng gói năm: kỳ mới bắt đầu lúc duyệt, không nối tiếp kỳ năm đang chạy.
    more = _buy(owner, ops, plan="teams", cycle="annual", seats=20)
    assert _ts(more["period_start"]) < expires
    plan = _plan(owner)
    assert plan["max_members"] == 20
    assert _ts(plan["plan_expires_at"]) == period.add_months(_ts(more["period_start"]), 12)
    assert _ts(plan["plan_expires_at"]) >= expires


def test_teams_can_reduce_seats_during_grace(app_factory: Callable[[], TestClient],
                                             no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="teams", seats=10)
    # Kỳ đã trả còn chạy: không giảm seat.
    res = owner.post("/api/tenant/plan-requests",
                     json={"plan": "teams", "cycle": "monthly", "seats": 2})
    assert res.status_code == 400 and res.json()["code"] == "seats_below_paid", res.text
    # Kỳ đã kết thúc hôm qua, đang trong thời gian ân hạn: giảm seat được.
    _set_expiry(owner, datetime.now(UTC) - timedelta(days=1))
    renew = _buy(owner, ops, plan="teams", cycle="monthly", seats=2)
    assert renew["kind"] == "renewal" and renew["seats"] == 2
    assert _plan(owner)["max_members"] == 2


def test_approve_rechecks_usage_for_legacy_teams(app_factory: Callable[[], TestClient],
                                                 no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="teams", seats=2)
    tenant_id = owner.get("/api/me").json()["tenant_id"]
    factory = owner.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        tenant = db.get(Tenant, uuid.UUID(tenant_id))
        assert tenant is not None
        tenant.plan_seats = None  # Teams cũ chưa có số seat đã trả: trần TEAMS_MAX_SEATS
        db.commit()
    res = owner.post("/api/tenant/plan-requests",
                     json={"plan": "teams", "cycle": "monthly", "seats": 2})
    assert res.status_code == 201, res.text
    # Trong lúc chờ duyệt, owner mời thêm người vượt số seat của yêu cầu.
    assert _invite(owner, "a@acme.vn").status_code == 201
    assert _invite(owner, "b@acme.vn").status_code == 201
    done = ops.post(f"/api/ops/plan-requests/{res.json()['id']}/approve", headers=OPS, json={})
    assert done.status_code == 409 and done.json()["code"] == "seats_below_usage", done.text


def test_accept_invite_after_expiry_uses_starter_limits(
        app_factory: Callable[[], TestClient], no_fallback: None, billing: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    ops = app_factory()
    _buy(owner, ops, plan="teams", seats=3)
    res = _invite(owner, "late@acme.vn")
    assert res.status_code == 201, res.text
    token = res.json()["link"].rsplit("/", 1)[1]
    # Quá hạn chót gia hạn nhưng chưa có request nào của workspace hạ gói.
    _set_expiry(owner, datetime.now(UTC) - timedelta(days=period.GRACE_DAYS + 1))

    # Nhận lời mời phải thấy gói đã hết (Starter, 1 người), không dùng hạn mức Teams.
    member = app_factory()
    res = member.post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 403, res.text
    assert _plan(owner)["plan"] == "starter"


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
