"""Quản trị thành viên của tenant (chỉ admin): danh sách, đổi vai trò, vô hiệu hoá, lời mời.

Mọi truy vấn lọc theo tenant của admin đang gọi; user hay lời mời của tenant khác trả 404.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...auth.accounts import AccountError
from ...auth.invites import create_invite, invite_link, invite_status, list_invites, revoke_invite
from ...auth.sessions import revoke_all
from ...core.errors import NotFoundError
from ...store.models import Invite, User, UserIdentity
from ..auth_schemas import InviteCreate, InviteCreated, InviteOut, UserOut, UserPatch
from ..deps import AdminDep, SessionDep

router = APIRouter(prefix="/admin", tags=["admin"])


def _user_out(user: User, github_login: str | None) -> UserOut:
    return UserOut(id=user.id, email=user.email, name=user.name, job_title=user.job_title,
                   role=user.role, is_active=user.is_active,
                   has_password=user.password_hash is not None, github_login=github_login,
                   created_at=user.created_at, last_login_at=user.last_login_at)


def _invite_out(inv: Invite) -> InviteOut:
    return InviteOut(id=inv.id, email=inv.email, name=inv.name, role=inv.role,
                     status=invite_status(inv),  # type: ignore[arg-type]
                     created_at=inv.created_at, expires_at=inv.expires_at,
                     invited_by=inv.invited_by)


def _tenant_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = db.scalar(select(User).where(User.tenant_id == tenant_id, User.id == user_id))
    if user is None:
        raise NotFoundError("user")
    return user


def _active_admins(db: Session, tenant_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(User)
                     .where(User.tenant_id == tenant_id, User.role == "admin",
                            User.is_active.is_(True))) or 0


@router.get("/users")
def users(session: SessionDep, admin: AdminDep) -> list[UserOut]:
    t = admin.tenant.id
    # Không dùng Result.tuples(): SQLAlchemy 2.1 bỏ nó và dict() không đọc được kết quả.
    pairs = session.execute(select(UserIdentity.user_id, UserIdentity.login)
                            .where(UserIdentity.tenant_id == t,
                                   UserIdentity.provider == "github")).all()
    logins = {user_id: login for user_id, login in pairs}
    rows = session.scalars(select(User).where(User.tenant_id == t).order_by(User.created_at))
    return [_user_out(u, logins.get(u.id)) for u in rows]


@router.patch("/users/{user_id}")
def patch_user(user_id: uuid.UUID, body: UserPatch, session: SessionDep,
               admin: AdminDep) -> UserOut:
    """Đổi vai trò hoặc vô hiệu hoá. Tenant luôn còn ít nhất một admin đang hoạt động.
    Vô hiệu hoá thì thu hồi mọi phiên của user đó ngay."""
    user = _tenant_user(session, admin.tenant.id, user_id)
    losing_admin = user.role == "admin" and user.is_active and (
        (body.role is not None and body.role != "admin") or body.is_active is False)
    if losing_admin and _active_admins(session, admin.tenant.id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "tenant phải còn ít nhất một admin")
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
        if not body.is_active:
            revoke_all(session, user.id)
    session.commit()
    identity = session.scalar(select(UserIdentity.login).where(UserIdentity.user_id == user.id,
                                                               UserIdentity.provider == "github"))
    return _user_out(user, identity)


@router.get("/invites")
def invites(session: SessionDep, admin: AdminDep) -> list[InviteOut]:
    return [_invite_out(i) for i in list_invites(session, admin.tenant.id)]


@router.post("/invites", status_code=status.HTTP_201_CREATED)
def new_invite(body: InviteCreate, session: SessionDep, admin: AdminDep) -> InviteCreated:
    """Trả link mời đúng một lần; admin tự gửi link cho người được mời."""
    try:
        raw, inv = create_invite(session, admin.user, email=body.email, role=body.role,
                                 name=body.name, job_title=body.job_title)
    except AccountError as exc:
        session.rollback()
        code = (status.HTTP_409_CONFLICT if str(exc) == "email đã có tài khoản"
                else status.HTTP_400_BAD_REQUEST)
        raise HTTPException(code, str(exc)) from exc
    session.commit()
    return InviteCreated(**_invite_out(inv).model_dump(), link=invite_link(raw))


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invite(invite_id: uuid.UUID, session: SessionDep, admin: AdminDep) -> Response:
    if not revoke_invite(session, admin.tenant.id, invite_id):
        raise NotFoundError("invite")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
