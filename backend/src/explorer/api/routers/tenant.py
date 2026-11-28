"""Workspace hiện tại: xem và đổi gói dịch vụ.

Bản Beta chưa có thanh toán nên đổi gói có hiệu lực ngay; chỉ owner của workspace được đổi
(như mục Billing của Supabase). Khi có thanh toán, đổi lên gói trả phí phải đi qua bước
thanh toán.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from sqlalchemy.orm import Session

from ...auth.audit import record
from ...auth.seats import seats_used
from ...core.plans import PlanLimits, limits_of
from ...tenancy import count_repos
from ..deps import ContextDep, OwnerDep, SessionDep, TenantDep, client_ip
from ..schemas import PlanIn, PlanOut

router = APIRouter(prefix="/tenant", tags=["tenant"])


def _plan_out(session: Session, limits: PlanLimits, tenant_id: uuid.UUID,
              repo_count: int) -> PlanOut:
    return PlanOut(plan=limits.plan, name=limits.name, max_repos=limits.max_repos,
                   max_files=limits.max_files, max_depth=limits.max_depth,
                   features=sorted(limits.features), repo_count=repo_count,
                   max_members=limits.max_members, seats_used=seats_used(session, tenant_id))


@router.get("/plan")
def get_plan(tenant: TenantDep, session: SessionDep, ctx: ContextDep) -> PlanOut:
    return _plan_out(session, limits_of(tenant.plan), tenant.id, count_repos(session, ctx))


@router.put("/plan")
def set_plan(body: PlanIn, request: Request, admin: OwnerDep, session: SessionDep) -> PlanOut:
    """Hạ gói không xóa repo và không gỡ thành viên: repo vượt hạn mức vẫn xem được call graph
    trong giới hạn gói mới, thành viên vượt số seat vẫn ở lại; chỉ không thêm được repo hay
    mời thêm người cho tới khi nằm trong hạn mức."""
    old = admin.tenant.plan
    admin.tenant.plan = body.plan
    if body.plan != old:
        record(session, "workspace.plan_changed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, details={"from": old, "to": body.plan},
               ip=client_ip(request))
    session.commit()
    return _plan_out(session, limits_of(admin.tenant.plan), admin.tenant.id,
                     count_repos(session, admin.context))
