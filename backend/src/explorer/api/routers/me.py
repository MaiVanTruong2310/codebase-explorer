"""Người dùng hiện tại: hồ sơ, đổi mật khẩu, phiên đăng nhập, gỡ liên kết GitHub / Google."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response, status

from ...auth.identity_login import IdentityLoginError, Provider, identity_of, unlink_identity
from ...auth.passwords import WeakPasswordError, hash_password, verify_password
from ...auth.sessions import list_sessions, revoke_all, revoke_session
from ...core.errors import NotFoundError
from ...store.models import User
from ..auth_schemas import MeOut, PasswordChangeIn, ProfileIn, SessionOut
from ..deps import Principal, PrincipalDep, SessionDep

router = APIRouter(prefix="/me", tags=["me"])


def me_out(session: SessionDep, principal: Principal) -> MeOut:
    user, tenant = principal.user, principal.tenant
    github = identity_of(session, user, "github")
    google = identity_of(session, user, "google")
    return MeOut(id=user.id, email=user.email, name=user.name, job_title=user.job_title,
                 role=user.role, tenant_id=tenant.id, tenant_name=tenant.name,
                 tenant_slug=tenant.slug, plan=tenant.plan,
                 has_password=user.password_hash is not None,
                 github_login=github.login if github else None,
                 google_email=google.login if google else None,
                 auth="session" if principal.session is not None else "test-account")


def _require_session(principal: Principal) -> uuid.UUID:
    if principal.session is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "tài khoản test không có phiên đăng nhập")
    return principal.session.id


@router.get("")
def me(session: SessionDep, principal: PrincipalDep) -> MeOut:
    return me_out(session, principal)


@router.patch("")
def update_profile(body: ProfileIn, session: SessionDep, principal: PrincipalDep) -> MeOut:
    user = principal.user
    if body.name is not None:
        user.name = body.name.strip()
    if "job_title" in body.model_fields_set:
        user.job_title = (body.job_title or "").strip() or None
    session.commit()
    return me_out(session, principal)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChangeIn, session: SessionDep,
                    principal: PrincipalDep) -> Response:
    """Đổi mật khẩu và thu hồi mọi phiên khác của user (giữ phiên hiện tại)."""
    current = _require_session(principal)
    user: User = principal.user
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mật khẩu hiện tại không đúng")
    try:
        user.password_hash = hash_password(body.new_password)
    except WeakPasswordError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    revoke_all(session, user.id, keep=current)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions")
def sessions(session: SessionDep, principal: PrincipalDep) -> list[SessionOut]:
    current = principal.session.id if principal.session else None
    return [SessionOut.model_validate(s).model_copy(update={"current": s.id == current})
            for s in list_sessions(session, principal.user.id)]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(session_id: uuid.UUID, session: SessionDep, principal: PrincipalDep) -> Response:
    if not revoke_session(session, principal.user.id, session_id):
        raise NotFoundError("session")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/identities/{provider}", status_code=status.HTTP_204_NO_CONTENT)
def unlink(provider: Provider, session: SessionDep, principal: PrincipalDep) -> Response:
    """Gỡ liên kết GitHub hoặc Google; từ chối nếu đó là cách đăng nhập cuối cùng."""
    try:
        removed = unlink_identity(session, principal.user, provider)
    except IdentityLoginError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "cần đặt mật khẩu hoặc liên kết cách đăng nhập khác trước khi "
                            "gỡ liên kết này") from exc
    if not removed:
        raise NotFoundError("identity")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
