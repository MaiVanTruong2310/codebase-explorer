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

from ..assistant.llm import Llm
from ..auth.login_ips import note_access
from ..auth.policy import enforce_workspace_access
from ..auth.rate_limit import LoginLimiter, SendLimiter
from ..auth.rbac import is_admin, is_owner
from ..auth.sessions import COOKIE_NAME, now, resolve_session
from ..billing.contracts import limits_for
from ..billing.period import expire_if_due
from ..core.config import get_settings
from ..core.plans import PlanLimits
from ..mail import Mailer
from ..store.models import AuthSession, Membership, Tenant, User
from ..tenancy import RepoScope, TenantContext, dev_context, open_repo
from ..worker.upstream import UpstreamCache


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


@dataclass(frozen=True, slots=True)
class Account:
    """Người đã đăng nhập, có thể chưa thuộc workspace nào (`tenant`, `membership` là None).
    `session` là None khi chạy dưới tài khoản test (không có cookie)."""

    user: User
    session: AuthSession | None
    tenant: Tenant | None
    membership: Membership | None


@dataclass(frozen=True, slots=True)
class Principal:
    """Người đang gọi API trong workspace đang chọn; vai trò lấy từ membership của workspace
    đó. `session` là None khi chạy dưới tài khoản test (không có cookie)."""

    user: User
    tenant: Tenant
    session: AuthSession | None
    membership: Membership

    @property
    def role(self) -> str:
        return self.membership.role

    @property
    def context(self) -> TenantContext:
        return TenantContext.of(self.membership)


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "chưa đăng nhập")


def get_account(request: Request, session: SessionDep) -> Account:
    raw = request.cookies.get(COOKIE_NAME)
    if raw:
        # Cookie sai hoặc hết hạn thì trả 401, không lùi về tài khoản test: giao diện cần
        # biết phiên đã mất để đưa người dùng về trang đăng nhập.
        active = resolve_session(session, raw, client_ip(request))
        if active is None:
            raise _unauthorized()
        return Account(active.user, active.session, active.tenant, active.membership)
    if not get_settings().dev_fallback_active:
        raise _unauthorized()
    ctx = dev_context(session)
    user = session.get(User, ctx.user_id)
    tenant = session.scalar(select(Tenant).where(Tenant.id == ctx.tenant_id))
    membership = session.get(Membership, (ctx.tenant_id, ctx.user_id))
    assert user is not None and tenant is not None and membership is not None
    return Account(user, None, tenant, membership)


AccountDep = Annotated[Account, Depends(get_account)]


def get_principal(account: AccountDep, session: SessionDep) -> Principal:
    """Người gọi trong workspace đang chọn. Request đi qua đây là request dùng dữ liệu của
    workspace, nên IP của phiên được ghi cho workspace này nếu là workspace công ty
    (auth/login_ips.py::note_access)."""
    if account.tenant is None or account.membership is None:
        # Mã ổn định để giao diện đưa người dùng tới trang tạo workspace.
        raise HTTPException(status.HTTP_409_CONFLICT, "no_workspace")
    if account.user.must_change_password:
        # Đang dùng mật khẩu tạm do công ty cấp: phải đổi mật khẩu (POST /me/password) trước.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "password_change_required")
    # Enterprise: hợp đồng hết hạn, bắt buộc MFA, hạn phiên (auth/policy.py).
    enforce_workspace_access(session, account.tenant, account.user, account.session, now())
    # Quá hạn gia hạn thì về Starter trước khi dùng gói (billing/period.py). Thường chỉ là một
    # phép so sánh ngày trong bộ nhớ, không truy vấn thêm.
    expired = expire_if_due(session, account.tenant, now())
    noted = account.session is not None and note_access(session, account.session,
                                                        account.tenant, now())
    if expired or noted:
        session.commit()
    return Principal(account.user, account.tenant, account.session, account.membership)


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def get_context(principal: PrincipalDep) -> TenantContext:
    return principal.context


ContextDep = Annotated[TenantContext, Depends(get_context)]


def get_tenant(principal: PrincipalDep) -> Tenant:
    return principal.tenant


TenantDep = Annotated[Tenant, Depends(get_tenant)]


def get_plan(tenant: TenantDep, session: SessionDep) -> PlanLimits:
    """Hạn mức theo gói của workspace hiện tại (core.plans), kèm hợp đồng Enterprise nếu có
    (billing/contracts.py)."""
    return limits_for(session, tenant)


PlanDep = Annotated[PlanLimits, Depends(get_plan)]


def require_admin(principal: PrincipalDep) -> Principal:
    """Owner hoặc admin của workspace đang chọn."""
    if not is_admin(principal.context):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cần quyền admin")
    return principal


AdminDep = Annotated[Principal, Depends(require_admin)]


def require_owner(principal: PrincipalDep) -> Principal:
    if not is_owner(principal.context):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cần quyền owner")
    return principal


OwnerDep = Annotated[Principal, Depends(require_owner)]


def get_scope(repo_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> RepoScope:
    return open_repo(session, ctx, repo_id)


ScopeDep = Annotated[RepoScope, Depends(get_scope)]


def get_login_limiter(request: Request) -> LoginLimiter:
    limiter: LoginLimiter = request.app.state.login_limiter
    return limiter


LimiterDep = Annotated[LoginLimiter, Depends(get_login_limiter)]


def get_mailer(request: Request) -> Mailer:
    """Bộ gửi email (mail/sender.py); test thay `app.state.mailer` bằng LogMailer."""
    mailer: Mailer = request.app.state.mailer
    return mailer


MailerDep = Annotated[Mailer, Depends(get_mailer)]


def get_send_limiter(request: Request) -> SendLimiter:
    limiter: SendLimiter = request.app.state.send_limiter
    return limiter


SendLimitDep = Annotated[SendLimiter, Depends(get_send_limiter)]


def get_assistant_limiter(request: Request) -> SendLimiter:
    """Trần lượt hỏi của trợ lý tư vấn (mỗi IP và toàn hệ thống); xem `Settings.assistant_*`."""
    limiter: SendLimiter = request.app.state.assistant_limiter
    return limiter


AssistantLimitDep = Annotated[SendLimiter, Depends(get_assistant_limiter)]


def get_assistant_llm(request: Request) -> Llm | None:
    """Bộ gọi AI của trợ lý (assistant/llm.py); None khi chưa có khoá. Test thay bằng bản giả."""
    llm: Llm | None = request.app.state.assistant_llm
    return llm


AssistantLlmDep = Annotated[Llm | None, Depends(get_assistant_llm)]


def get_upstream(request: Request) -> UpstreamCache:
    """Bộ đệm kiểm tra commit mới của nguồn repo (worker/upstream.py); test thay `checker`."""
    cache: UpstreamCache = request.app.state.upstream
    return cache


UpstreamDep = Annotated[UpstreamCache, Depends(get_upstream)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "-"
