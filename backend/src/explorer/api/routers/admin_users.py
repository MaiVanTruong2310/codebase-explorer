"""Quản trị thành viên của workspace (owner/admin): danh sách, đổi vai trò, khoá, gỡ khỏi
workspace, lời mời.

Thao tác trên membership của workspace đang chọn, không đụng tài khoản: khoá hay gỡ ở đây
không ảnh hưởng workspace khác của người đó. Chỉ owner đổi được vai trò owner hoặc thao tác
trên owner; workspace luôn còn ít nhất một owner (auth/workspaces.py).

Mọi truy vấn lọc theo workspace của người gọi; thành viên hay lời mời của workspace khác
trả 404.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth.accounts import AccountError
from ...auth.email_flow import send_invite
from ...auth.invites import create_invite, invite_link, invite_status, list_invites, revoke_invite
from ...auth.rbac import can_manage_member
from ...auth.workspaces import WorkspaceError, ensure_owner_remains
from ...core.errors import NotFoundError
from ...store.models import Invite, Membership, User, UserIdentity
from ..auth_schemas import (
    InviteCreate,
    InviteCreated,
    InviteOut,
    UserOut,
    UserPatch,
    invite_role,
    workspace_role,
)
from ..deps import AdminDep, MailerDep, Principal, SendLimitDep, SessionDep, client_ip

router = APIRouter(prefix="/admin", tags=["admin"])


def _user_out(user: User, member: Membership, github_login: str | None) -> UserOut:
    return UserOut(id=user.id, email=user.email, name=user.name, job_title=user.job_title,
                   role=workspace_role(member.role),
                   is_active=member.is_active and user.is_active,
                   has_password=user.password_hash is not None, github_login=github_login,
                   created_at=user.created_at, last_login_at=user.last_login_at,
                   joined_at=member.created_at)


def _invite_out(inv: Invite) -> InviteOut:
    return InviteOut(id=inv.id, email=inv.email, name=inv.name, role=invite_role(inv.role),
                     status=invite_status(inv),  # type: ignore[arg-type]
                     created_at=inv.created_at, expires_at=inv.expires_at,
                     invited_by=inv.invited_by)


def _member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> tuple[User, Membership]:
    row = db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                     .where(Membership.tenant_id == tenant_id, User.id == user_id)).first()
    if row is None:
        raise NotFoundError("user")
    return row[0], row[1]


def _github_login(db: Session, user_id: uuid.UUID) -> str | None:
    return db.scalar(select(UserIdentity.login).where(UserIdentity.user_id == user_id,
                                                      UserIdentity.provider == "github"))


def _forbid_unless_manageable(admin: Principal, target: Membership,
                              new_role: str | None = None) -> None:
    if not can_manage_member(admin.role, target.role, new_role):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "chỉ owner được thay đổi owner hoặc trao vai trò owner")


@router.get("/users")
def users(session: SessionDep, admin: AdminDep) -> list[UserOut]:
    """Thành viên của workspace, theo thứ tự tham gia."""
    rows = session.execute(select(User, Membership)
                           .join(Membership, Membership.user_id == User.id)
                           .where(Membership.tenant_id == admin.tenant.id)
                           .order_by(Membership.created_at)).all()
    ids = [u.id for u, _ in rows]
    # Không dùng Result.tuples(): SQLAlchemy 2.1 bỏ nó và dict() không đọc được kết quả.
    pairs = session.execute(select(UserIdentity.user_id, UserIdentity.login)
                            .where(UserIdentity.user_id.in_(ids),
                                   UserIdentity.provider == "github")).all() if ids else []
    logins = {user_id: login for user_id, login in pairs}
    return [_user_out(u, m, logins.get(u.id)) for u, m in rows]


@router.patch("/users/{user_id}")
def patch_user(user_id: uuid.UUID, body: UserPatch, session: SessionDep,
               admin: AdminDep) -> UserOut:
    """Đổi vai trò hoặc khoá/mở khoá trong workspace. Người bị khoá vẫn đăng nhập được và
    dùng các workspace khác; phiên đang mở workspace này tự chuyển sang workspace khác."""
    user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member, body.role)
    try:
        ensure_owner_remains(session, member, new_role=body.role,
                             deactivate=body.is_active is False)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if body.role is not None:
        member.role = body.role
    if body.is_active is not None:
        member.is_active = body.is_active
    session.commit()
    return _user_out(user, member, _github_login(session, user.id))


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(user_id: uuid.UUID, session: SessionDep, admin: AdminDep) -> Response:
    """Gỡ thành viên khỏi workspace (mất luôn quyền repo trong workspace này). Tài khoản vẫn
    còn; muốn quay lại phải được mời lại."""
    _user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member)
    try:
        ensure_owner_remains(session, member, remove=True)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    session.delete(member)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/invites")
def invites(session: SessionDep, admin: AdminDep) -> list[InviteOut]:
    return [_invite_out(i) for i in list_invites(session, admin.tenant.id)]


@router.post("/invites", status_code=status.HTTP_201_CREATED)
def new_invite(body: InviteCreate, request: Request, session: SessionDep, admin: AdminDep,
               mailer: MailerDep, limiter: SendLimitDep) -> InviteCreated:
    """Gửi link mời qua email và trả link đúng một lần (gửi email hỏng thì admin tự gửi
    link). Mời được cả email đã có tài khoản (người đó đăng nhập rồi tham gia). 429 khi mời
    cùng một email hoặc từ cùng IP quá nhiều lần."""
    if not limiter.allow(f"invite:{body.email.strip().lower()}", client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "đã gửi nhiều lời mời, thử lại sau ít phút")
    try:
        raw, inv = create_invite(session, admin.tenant.id, admin.user, email=body.email,
                                 role=body.role, name=body.name, job_title=body.job_title)
    except AccountError as exc:
        session.rollback()
        code = (status.HTTP_409_CONFLICT if str(exc) == "đã là thành viên"
                else status.HTTP_400_BAD_REQUEST)
        raise HTTPException(code, str(exc)) from exc
    session.commit()
    sent = send_invite(session, mailer, inv, raw, admin.user)
    return InviteCreated(**_invite_out(inv).model_dump(), link=invite_link(raw), email_sent=sent)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invite(invite_id: uuid.UUID, session: SessionDep, admin: AdminDep) -> Response:
    if not revoke_invite(session, admin.tenant.id, invite_id):
        raise NotFoundError("invite")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
