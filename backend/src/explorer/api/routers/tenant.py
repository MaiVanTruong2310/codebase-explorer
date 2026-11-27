"""Workspace hiện tại: xem và đổi gói dịch vụ.

Bản Beta chưa có đăng nhập và thanh toán nên đổi gói có hiệu lực ngay. Khi có auth, chỉ
Admin được đổi; khi có thanh toán, đổi lên gói trả phí phải đi qua bước thanh toán.
"""

from __future__ import annotations

from fastapi import APIRouter

from ...core.plans import PlanLimits, limits_of
from ...tenancy import list_repos
from ..deps import ContextDep, SessionDep, TenantDep
from ..schemas import PlanIn, PlanOut

router = APIRouter(prefix="/tenant", tags=["tenant"])


def _plan_out(limits: PlanLimits, repo_count: int) -> PlanOut:
    return PlanOut(plan=limits.plan, name=limits.name, max_repos=limits.max_repos,
                   max_files=limits.max_files, max_depth=limits.max_depth,
                   features=sorted(limits.features), repo_count=repo_count)


@router.get("/plan")
def get_plan(tenant: TenantDep, session: SessionDep, ctx: ContextDep) -> PlanOut:
    return _plan_out(limits_of(tenant.plan), len(list_repos(session, ctx)))


@router.put("/plan")
def set_plan(body: PlanIn, tenant: TenantDep, session: SessionDep, ctx: ContextDep) -> PlanOut:
    """Hạ gói không xóa repo: repo vượt hạn mức vẫn xem được call graph trong giới hạn gói
    mới, nhưng không thêm được repo mới cho tới khi số repo nằm trong hạn mức."""
    tenant.plan = body.plan
    session.commit()
    return _plan_out(limits_of(tenant.plan), len(list_repos(session, ctx)))
