"""Số liệu tổng hợp toàn nền tảng cho Operator (`GET /ops/overview`).

Chỉ trả siêu dữ liệu của từng workspace: tên, slug, ngày tạo, gói, số thành viên, số người bật
MFA và doanh thu tháng ước tính. Không trả email, tên người dùng, repo hay mã nguồn.

Doanh thu là ước tính, không phải tiền đã thu: lấy từ yêu cầu nâng gói đã được duyệt gần nhất
của workspace cho đúng gói hiện tại (`plan_requests.amount_vnd` chốt lúc tạo yêu cầu, chia cho
số tháng của chu kỳ). Workspace Starter tính 0; Enterprise báo giá riêng nên `mrr` là None;
gói trả phí không có yêu cầu được duyệt (Operator đổi tay) tính 0 và `cycle` là None.

Trước đây trang Operator tính các số này từ dữ liệu giả trong localStorage của trình duyệt nên
luôn ra 0 với khách thật. Nay đọc từ DB, mỗi bảng một truy vấn gộp (không N+1).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..billing.period import effective_plan
from ..core.plans import MONTHS
from ..store.models import Membership, PlanRequest, Tenant, User, UserMfa

# Giới hạn vệ sinh: số workspace tối đa trả về một lần.
MAX_TENANTS = 5000
ADMIN_ROLES = ("owner", "admin")


@dataclass(frozen=True)
class TenantOverview:
    tenant_id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    plan: str
    members: int
    active_members: int
    admins: int
    mfa_members: int
    cycle: str | None
    mrr: int | None


def _member_counts(db: Session) -> dict[uuid.UUID, tuple[int, int, int, int]]:
    """tenant_id -> (tổng, đang hoạt động, admin đang hoạt động, đang hoạt động có bật MFA)."""
    active = Membership.is_active.is_(True) & User.is_active.is_(True)
    mfa = UserMfa.enabled_at.is_not(None)
    rows = db.execute(
        select(
            Membership.tenant_id,
            func.count(),
            func.count().filter(active),
            func.count().filter(active & Membership.role.in_(ADMIN_ROLES)),
            func.count().filter(active & mfa),
        )
        .join(User, User.id == Membership.user_id)
        .outerjoin(UserMfa, UserMfa.user_id == Membership.user_id)
        .group_by(Membership.tenant_id)
    ).all()
    return {r[0]: (r[1], r[2], r[3], r[4]) for r in rows}


def _latest_approved(db: Session) -> dict[uuid.UUID, PlanRequest]:
    """Yêu cầu nâng gói đã duyệt gần nhất của từng workspace."""
    rows = db.scalars(
        select(PlanRequest).where(PlanRequest.status == "approved")
        .order_by(PlanRequest.decided_at.asc().nulls_first(), PlanRequest.created_at.asc())
    )
    latest: dict[uuid.UUID, PlanRequest] = {}
    for row in rows:
        latest[row.tenant_id] = row
    return latest


def _estimate(plan: str, req: PlanRequest | None) -> tuple[str | None, int | None]:
    """(chu kỳ, doanh thu tháng ước tính) của một workspace đang ở gói `plan`."""
    if plan == "enterprise":
        return None, None
    if plan == "starter" or req is None or req.to_plan != plan:
        return None, 0
    months = MONTHS.get(req.cycle, 1)  # type: ignore[call-overload]
    return req.cycle, round(req.amount_vnd / months)


def platform_overview(db: Session) -> list[TenantOverview]:
    """Mọi workspace, mới nhất trước, tối đa MAX_TENANTS."""
    tenants = db.scalars(select(Tenant).order_by(Tenant.created_at.desc()).limit(MAX_TENANTS))
    counts = _member_counts(db)
    approved = _latest_approved(db)
    now = datetime.now(UTC)
    out: list[TenantOverview] = []
    for t in tenants:
        total, active, admins, mfa = counts.get(t.id, (0, 0, 0, 0))
        # Gói hiệu lực: workspace quá hạn mà chưa ai chạy `expire_if_due` (không có request,
        # cron chưa chạy) tính là Starter, không thổi phồng doanh thu và số workspace trả phí.
        plan = effective_plan(t, now)
        cycle, mrr = _estimate(plan, approved.get(t.id))
        out.append(TenantOverview(
            tenant_id=t.id, name=t.name, slug=t.slug, created_at=t.created_at, plan=plan,
            members=total, active_members=active, admins=admins, mfa_members=mfa,
            cycle=cycle, mrr=mrr,
        ))
    return out
