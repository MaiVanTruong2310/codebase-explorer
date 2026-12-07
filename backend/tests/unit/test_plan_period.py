"""Tính kỳ hạn gói (billing/period.py), không cần DB."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from explorer.billing import period
from explorer.store.models import PlanRequest, Tenant

NOW = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


def test_add_months_clamps_to_month_end() -> None:
    jan31 = datetime(2026, 1, 31, 8, tzinfo=UTC)
    assert period.add_months(jan31, 1) == datetime(2026, 2, 28, 8, tzinfo=UTC)
    assert period.add_months(datetime(2027, 12, 31, tzinfo=UTC), 2) \
        == datetime(2028, 2, 29, tzinfo=UTC)
    assert period.add_months(datetime(2026, 11, 15, tzinfo=UTC), 12) \
        == datetime(2027, 11, 15, tzinfo=UTC)
    assert period.add_months(datetime(2026, 12, 10, tzinfo=UTC), 1) \
        == datetime(2027, 1, 10, tzinfo=UTC)


def _req(from_plan: str, to_plan: str, cycle: str = "monthly", seats: int = 1) -> PlanRequest:
    return PlanRequest(from_plan=from_plan, to_plan=to_plan, cycle=cycle, seats=seats)


def test_new_paid_plan_starts_now() -> None:
    tenant = Tenant(plan="starter")
    req = _req("starter", "pro", "annual")
    period.apply_approved(tenant, req, NOW)
    assert tenant.plan == "pro" and tenant.plan_started_at == NOW
    assert tenant.plan_expires_at == datetime(2027, 12, 1, 9, 30, tzinfo=UTC)
    assert req.period_start == NOW and req.kind == "upgrade"


def test_renewal_continues_from_expiry_and_keeps_start() -> None:
    signed = NOW - timedelta(days=200)
    expires = NOW + timedelta(days=5)
    tenant = Tenant(plan="pro", plan_started_at=signed, plan_expires_at=expires)
    req = _req("pro", "pro")
    period.apply_approved(tenant, req, NOW)
    assert req.kind == "renewal" and req.period_start == expires
    assert tenant.plan_expires_at == period.add_months(expires, 1)
    assert tenant.plan_started_at == signed


def test_renewal_after_grace_starts_now() -> None:
    old = NOW - timedelta(days=period.GRACE_DAYS + 1)
    tenant = Tenant(plan="pro", plan_started_at=old - timedelta(days=30), plan_expires_at=old)
    req = _req("pro", "pro")
    period.apply_approved(tenant, req, NOW)
    assert req.period_start == NOW


def test_legacy_paid_plan_without_expiry_starts_now() -> None:
    tenant = Tenant(plan="teams")
    req = _req("teams", "teams", seats=7)
    period.apply_approved(tenant, req, NOW)
    assert req.period_start == NOW and tenant.plan_started_at == NOW
    assert tenant.plan_seats == 7 and tenant.plan_cycle == "monthly"


def test_teams_renewal_same_seats_continues_from_expiry() -> None:
    expires = NOW + timedelta(days=20)
    tenant = Tenant(plan="teams", plan_started_at=NOW - timedelta(days=10),
                    plan_expires_at=expires, plan_seats=5)
    req = _req("teams", "teams", seats=5)
    period.apply_approved(tenant, req, NOW)
    assert req.period_start == expires and tenant.plan_seats == 5


def test_teams_more_seats_mid_period_starts_now() -> None:
    # Thêm seat có hiệu lực ngay: không được nối tiếp kỳ cũ (dùng thêm seat miễn phí).
    signed = NOW - timedelta(days=10)
    tenant = Tenant(plan="teams", plan_started_at=signed,
                    plan_expires_at=NOW + timedelta(days=300), plan_seats=2)
    req = _req("teams", "teams", seats=50)
    period.apply_approved(tenant, req, NOW)
    assert req.period_start == NOW
    assert tenant.plan_expires_at == period.add_months(NOW, 1)
    assert tenant.plan_seats == 50 and tenant.plan_started_at == signed


def test_shortens_paid_period_only_when_adding_seats_mid_period() -> None:
    annual = Tenant(plan="teams", plan_expires_at=NOW + timedelta(days=330), plan_seats=5)
    assert period.shortens_paid_period(annual, "teams", "monthly", 6, NOW)
    assert not period.shortens_paid_period(annual, "teams", "annual", 6, NOW)
    # Không thêm seat (gia hạn nối tiếp ngày hết hạn) thì không kéo lùi.
    assert not period.shortens_paid_period(annual, "teams", "monthly", 5, NOW)
    # Kỳ sắp hết, ngắn hơn một tháng: gói tháng không kéo lùi.
    ending = Tenant(plan="teams", plan_expires_at=NOW + timedelta(days=10), plan_seats=5)
    assert not period.shortens_paid_period(ending, "teams", "monthly", 6, NOW)
    # Kỳ đã kết thúc (đang ân hạn): không còn gì để mất.
    grace = Tenant(plan="teams", plan_expires_at=NOW - timedelta(days=1), plan_seats=5)
    assert not period.shortens_paid_period(grace, "teams", "monthly", 6, NOW)


def test_in_paid_period_excludes_grace() -> None:
    assert period.in_paid_period(Tenant(plan="pro", plan_expires_at=NOW + timedelta(hours=1)),
                                 NOW)
    assert not period.in_paid_period(Tenant(plan="pro", plan_expires_at=NOW - timedelta(hours=1)),
                                     NOW)
    assert not period.in_paid_period(Tenant(plan="pro"), NOW)


def test_still_valid_covers_grace() -> None:
    assert not period.still_valid(Tenant(plan="pro"), NOW)
    in_grace = Tenant(plan="pro", plan_expires_at=NOW - timedelta(days=period.GRACE_DAYS - 1))
    assert period.still_valid(in_grace, NOW)
    past = Tenant(plan="pro", plan_expires_at=NOW - timedelta(days=period.GRACE_DAYS + 1))
    assert not period.still_valid(past, NOW)


def test_effective_plan_is_starter_after_grace() -> None:
    assert period.effective_plan(Tenant(plan="pro"), NOW) == "pro"  # không có kỳ hạn
    in_grace = Tenant(plan="teams", plan_expires_at=NOW - timedelta(days=period.GRACE_DAYS - 1))
    assert period.effective_plan(in_grace, NOW) == "teams"
    past = Tenant(plan="teams", plan_expires_at=NOW - timedelta(days=period.GRACE_DAYS + 1))
    assert period.effective_plan(past, NOW) == "starter"
    assert past.plan == "teams"  # chỉ đọc, không đổi đối tượng


def test_renew_by_adds_grace() -> None:
    assert period.renew_by(None) is None
    assert period.renew_by(NOW) == NOW + timedelta(days=period.GRACE_DAYS)
