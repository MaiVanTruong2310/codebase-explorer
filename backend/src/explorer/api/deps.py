"""Phụ thuộc dùng chung của các router: phiên DB, ngữ cảnh tenant, phạm vi repo."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from ..core.errors import NotFoundError
from ..core.plans import PlanLimits, limits_of
from ..store.models import Tenant
from ..tenancy import RepoScope, TenantContext, dev_context, open_repo


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_context(session: SessionDep) -> TenantContext:
    """Chưa có auth: mọi request chạy dưới tài khoản test. Khi làm auth, lấy từ phiên đăng
    nhập ở đây; router và truy vấn giữ nguyên."""
    return dev_context(session)


ContextDep = Annotated[TenantContext, Depends(get_context)]


def get_tenant(session: SessionDep, ctx: ContextDep) -> Tenant:
    tenant = session.get(Tenant, ctx.tenant_id)
    if tenant is None:
        raise NotFoundError("tenant")
    return tenant


TenantDep = Annotated[Tenant, Depends(get_tenant)]


def get_plan(tenant: TenantDep) -> PlanLimits:
    """Hạn mức theo gói của workspace hiện tại (xem core.plans)."""
    return limits_of(tenant.plan)


PlanDep = Annotated[PlanLimits, Depends(get_plan)]


def get_scope(repo_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> RepoScope:
    return open_repo(session, ctx, repo_id)


ScopeDep = Annotated[RepoScope, Depends(get_scope)]
