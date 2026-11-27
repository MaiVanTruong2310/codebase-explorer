"""Phụ thuộc dùng chung của các router: phiên DB, người đăng nhập, ngữ cảnh tenant, phạm vi
repo, quyền admin."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..auth.rate_limit import LoginLimiter
from ..auth.rbac import is_admin
from ..auth.sessions import COOKIE_NAME, resolve_session
from ..core.config import get_settings
from ..core.plans import PlanLimits, limits_of
from ..store.models import AuthSession, Tenant, User
from ..tenancy import RepoScope, TenantContext, dev_context, open_repo


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


@dataclass(frozen=True, slots=True)
class Principal:
    """Người đang gọi API. `session` là None khi chạy dưới tài khoản test (không có cookie)."""

    user: User
    tenant: Tenant
    session: AuthSession | None

    @property
    def context(self) -> TenantContext:
        return TenantContext.of(self.user)


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "chưa đăng nhập")


def get_principal(request: Request, session: SessionDep) -> Principal:
    raw = request.cookies.get(COOKIE_NAME)
    if raw:
        # Cookie sai hoặc hết hạn thì trả 401, không lùi về tài khoản test: giao diện cần
        # biết phiên đã mất để đưa người dùng về trang đăng nhập.
        active = resolve_session(session, raw)
        if active is None:
            raise _unauthorized()
        return Principal(active.user, active.tenant, active.session)
    if not get_settings().dev_auth_fallback:
        raise _unauthorized()
    ctx = dev_context(session)
    user = session.get(User, ctx.user_id)
    tenant = session.scalar(select(Tenant).where(Tenant.id == ctx.tenant_id))
    assert user is not None and tenant is not None
    return Principal(user, tenant, None)


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def get_context(principal: PrincipalDep) -> TenantContext:
    return principal.context


ContextDep = Annotated[TenantContext, Depends(get_context)]


def get_tenant(principal: PrincipalDep) -> Tenant:
    return principal.tenant


TenantDep = Annotated[Tenant, Depends(get_tenant)]


def get_plan(tenant: TenantDep) -> PlanLimits:
    """Hạn mức theo gói của workspace hiện tại (xem core.plans)."""
    return limits_of(tenant.plan)


PlanDep = Annotated[PlanLimits, Depends(get_plan)]


def require_admin(principal: PrincipalDep) -> Principal:
    if not is_admin(principal.context):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cần quyền admin")
    return principal


AdminDep = Annotated[Principal, Depends(require_admin)]


def get_scope(repo_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> RepoScope:
    return open_repo(session, ctx, repo_id)


ScopeDep = Annotated[RepoScope, Depends(get_scope)]


def get_login_limiter(request: Request) -> LoginLimiter:
    limiter: LoginLimiter = request.app.state.login_limiter
    return limiter


LimiterDep = Annotated[LoginLimiter, Depends(get_login_limiter)]
