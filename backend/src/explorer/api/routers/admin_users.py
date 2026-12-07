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
from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...auth import notify
from ...auth.accounts import AccountError
from ...auth.audit import (
    MAX_PAGE,
    AuditAction,
    AuditRow,
    ip_visible,
    list_events,
    owner_ids,
    record,
)
from ...auth.email_flow import send_invite
from ...auth.invites import create_invite, invite_link, invite_status, list_invites, revoke_invite
from ...auth.login_ips import is_company, member_ips
from ...auth.provisioning import provision_member, reissue_member_password, reset_member_mfa
from ...auth.rbac import OWNER, can_manage_member
from ...auth.sessions import now, revoke_all, revoke_mcp_access
from ...auth.workspaces import WorkspaceError, ensure_owner_remains, membership_of
from ...core.config import get_settings
from ...core.errors import NotFoundError, PlanLimitError
from ...core.plans import check_can_suspend, check_member_role, limits_of
from ...store.models import AuditEvent, Invite, Membership, User, UserIdentity
from ..auth_schemas import (
    AuditEventOut,
    AuditPage,
    AuditUserOut,
    InviteCreate,
    InviteCreated,
    InviteOut,
    MemberBulkIn,
    MemberBulkOut,
    MemberBulkRow,
    MemberCreate,
    MemberCredential,
    MemberIpOut,
    MemberIpsOut,
    TempPasswordIn,
    UserOut,
    UserPatch,
    WorkspaceLoginIpsOut,
    invite_role,
    workspace_role,
)
from ..deps import AdminDep, MailerDep, Principal, SendLimitDep, SessionDep, client_ip

router = APIRouter(prefix="/admin", tags=["admin"])


def _user_out(user: User, member: Membership, github_login: str | None, *,
              show_activity: bool) -> UserOut:
    """`show_activity`: lần đăng nhập gần nhất (của cả tài khoản) chỉ hiện ở workspace công ty;
    chủ nhà Teams không theo dõi hoạt động của thành viên."""
    return UserOut(id=user.id, email=user.email, name=user.name, job_title=user.job_title,
                   role=workspace_role(member.role),
                   is_active=member.is_active and user.is_active,
                   has_password=user.password_hash is not None, github_login=github_login,
                   created_at=user.created_at,
                   last_login_at=user.last_login_at if show_activity else None,
                   joined_at=member.created_at,
                   email_verified=user.email_verified_at is not None,
                   account_kind="managed" if user.account_kind == "managed" else "personal",
                   pending_activation=user.must_change_password,
                   temp_password_expires_at=(user.temp_password_expires_at
                                             if user.must_change_password else None))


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
    company = is_company(admin.tenant)
    return [_user_out(u, m, logins.get(u.id), show_activity=company) for u, m in rows]


@router.patch("/users/{user_id}")
def patch_user(user_id: uuid.UUID, body: UserPatch, request: Request, session: SessionDep,
               admin: AdminDep, mailer: MailerDep) -> UserOut:
    """Đổi vai trò hoặc khoá/mở khoá trong workspace. Người bị khoá vẫn đăng nhập được và
    dùng các workspace khác; phiên đang mở workspace này tự chuyển sang workspace khác.

    Mỗi thay đổi thật (khác giá trị cũ) ghi một sự kiện. Sau khi commit, người bị đổi vai
    trò hay bị khoá nhận thư báo."""
    user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member, body.role)
    limits = limits_of(admin.tenant.plan)
    if body.role is not None and body.role != member.role:
        check_member_role(limits, body.role)
    if body.is_active is False and member.is_active:
        check_can_suspend(limits)  # Teams: chỉ gỡ khỏi workspace, không khoá
    try:
        ensure_owner_remains(session, member, new_role=body.role,
                             deactivate=body.is_active is False)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    ip = client_ip(request)
    old_role = member.role
    new_role = body.role if body.role is not None and body.role != old_role else None
    if new_role is not None:
        member.role = new_role
        record(session, "member.role_changed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, target_id=user.id,
               details={"from": old_role, "to": new_role}, ip=ip)
    new_active = (body.is_active if body.is_active is not None
                  and body.is_active != member.is_active else None)
    if new_active is not None:
        member.is_active = new_active
        if user.account_kind == "managed":
            # Tài khoản công ty chỉ có một nơi dùng: khoá là khoá cả tài khoản, đăng xuất ngay.
            user.is_active = new_active
            if not new_active:
                revoke_all(session, user.id)
        if not new_active:
            # Token MCP của người bị khoá trong workspace này mất hiệu lực luôn (không chỉ bị
            # chặn ở mỗi request), để mở khoá sau này không làm token cũ sống lại.
            revoke_mcp_access(session, user.id, admin.tenant.id)
        record(session, "member.reactivated" if new_active else "member.deactivated",
               tenant_id=admin.tenant.id, actor_id=admin.user.id, target_id=user.id, ip=ip)
    session.commit()
    if new_role is not None:
        notify.role_changed(mailer, user, admin.tenant, old_role, new_role, admin.user)
    if new_active is False:
        notify.deactivated(mailer, user, admin.tenant, admin.user)
    return _user_out(user, member, _github_login(session, user.id),
                     show_activity=is_company(admin.tenant))


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(user_id: uuid.UUID, request: Request, session: SessionDep, admin: AdminDep,
                mailer: MailerDep) -> Response:
    """Gỡ thành viên khỏi workspace (mất luôn quyền repo trong workspace này). Tài khoản vẫn
    còn; muốn quay lại phải được mời lại. Người bị gỡ nhận thư báo."""
    user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member)
    try:
        ensure_owner_remains(session, member, remove=True)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    details: dict[str, object] = {"role": member.role}
    managed_account = user.account_kind == "managed"
    if managed_account:
        details["email"] = user.email  # tài khoản bị xoá nên nhật ký giữ lại email
    record(session, "member.removed", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           target_id=user.id, details=details, ip=client_ip(request))
    # Thư báo chỉ cần email và tên; giữ bản sao vì tài khoản managed bị xoá bên dưới.
    recipient = User(email=user.email, name=user.name, is_active=user.is_active)
    if managed_account:
        # Tài khoản công ty không có nơi nào khác để đi: gỡ khỏi công ty là xoá tài khoản (email
        # dùng lại được khi nhân viên quay lại). Phiên và danh tính xoá theo.
        session.delete(user)
    else:
        session.delete(member)
        revoke_mcp_access(session, user.id, admin.tenant.id)
    session.commit()
    notify.removed(mailer, recipient, admin.tenant, admin.user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _credential(user: User, member: Membership, password: str, expires: datetime,
                admin: Principal) -> MemberCredential:
    return MemberCredential(
        user=_user_out(user, member, None, show_activity=is_company(admin.tenant)),
        temp_password=password, expires_at=expires)


def _provision_error(exc: AccountError) -> HTTPException:
    """409 khi trùng dữ liệu có sẵn, 400 khi dữ liệu sai. `PlanLimitError` không bắt ở đây:
    app đổi thành 403 `plan_limit` (giao dịch tự huỷ vì không commit)."""
    code = (status.HTTP_409_CONFLICT if str(exc) == "email đã có tài khoản"
            else status.HTTP_400_BAD_REQUEST)
    return HTTPException(code, str(exc))


@router.post("/members", status_code=status.HTTP_201_CREATED)
def create_member(body: MemberCreate, request: Request, session: SessionDep,
                  admin: AdminDep) -> MemberCredential:
    """Cấp tài khoản cho nhân viên (chỉ workspace Enterprise): tạo tài khoản managed với mật
    khẩu tạm, chỉ trả lần này. Email phải thuộc domain đã xác minh của công ty."""
    try:
        user, password, expires = provision_member(
            session, admin.tenant, admin.user, email=body.email, name=body.name,
            job_title=body.job_title, role=body.role, ttl_hours=body.ttl_hours,
            ip=client_ip(request))
        session.commit()
    except AccountError as exc:
        session.rollback()
        raise _provision_error(exc) from exc
    except IntegrityError as exc:
        session.rollback()  # trùng email đua với một lần đăng ký khác
        raise HTTPException(status.HTTP_409_CONFLICT, "email đã có tài khoản") from exc
    member = membership_of(session, admin.tenant.id, user.id)
    assert member is not None
    return _credential(user, member, password, expires, admin)


@router.post("/members/bulk")
def create_members_bulk(body: MemberBulkIn, request: Request, session: SessionDep,
                        admin: AdminDep) -> MemberBulkOut:
    """Cấp nhiều tài khoản một lần (tối đa 100, từ CSV trên giao diện). Mỗi dòng độc lập: dòng
    lỗi (sai domain, trùng email, hết seat) không chặn các dòng khác. Mật khẩu tạm chỉ có trong
    kết quả này."""
    rows: list[MemberBulkRow] = []
    ip = client_ip(request)
    for item in body.members:
        try:
            with session.begin_nested():
                user, password, expires = provision_member(
                    session, admin.tenant, admin.user, email=item.email, name=item.name,
                    job_title=item.job_title, role=item.role, ttl_hours=item.ttl_hours, ip=ip)
        except (AccountError, PlanLimitError) as exc:
            rows.append(MemberBulkRow(email=item.email.strip().lower(), ok=False,
                                      error=str(exc)))
            continue
        except IntegrityError:
            # Trùng email đua với một lần đăng ký khác (unique index): savepoint của dòng này
            # đã huỷ, các dòng khác giữ nguyên.
            rows.append(MemberBulkRow(email=item.email.strip().lower(), ok=False,
                                      error="email đã có tài khoản"))
            continue
        member = membership_of(session, admin.tenant.id, user.id)
        assert member is not None
        rows.append(MemberBulkRow(email=user.email, ok=True,
                                  credential=_credential(user, member, password, expires,
                                                         admin)))
    session.commit()
    return MemberBulkOut(results=rows)


@router.post("/users/{user_id}/temp-password")
def reissue_temp_password(user_id: uuid.UUID, body: TempPasswordIn, request: Request,
                          session: SessionDep, admin: AdminDep) -> MemberCredential:
    """Cấp lại mật khẩu tạm cho tài khoản công ty (quên mật khẩu, hoặc mật khẩu tạm hết hạn
    trước khi kích hoạt). Mật khẩu cũ và mọi phiên của người đó mất hiệu lực."""
    user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member)
    try:
        password, expires = reissue_member_password(
            session, admin.tenant, admin.user, user, ttl_hours=body.ttl_hours,
            ip=client_ip(request))
    except AccountError as exc:
        session.rollback()
        raise _provision_error(exc) from exc
    session.commit()
    return _credential(user, member, password, expires, admin)


@router.post("/users/{user_id}/mfa/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_mfa(user_id: uuid.UUID, request: Request, session: SessionDep,
              admin: AdminDep) -> Response:
    """Gỡ xác thực 2 lớp của nhân viên mất thiết bị (tài khoản do công ty cấp). Admin không gỡ
    được MFA của chính mình qua đây (dùng mã khôi phục, hoặc nhờ owner/Operator)."""
    user, member = _member(session, admin.tenant.id, user_id)
    _forbid_unless_manageable(admin, member)
    if user.id == admin.user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "không tự gỡ xác thực 2 lớp của mình; nhờ owner hoặc Operator")
    try:
        done = reset_member_mfa(session, admin.tenant, admin.user, user, ip=client_ip(request))
    except AccountError as exc:
        session.rollback()
        raise _provision_error(exc) from exc
    if not done:
        raise HTTPException(status.HTTP_409_CONFLICT, "tài khoản chưa bật xác thực 2 lớp")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/login-ips")
def login_ips(request: Request, session: SessionDep, admin: AdminDep) -> WorkspaceLoginIpsOut:
    """IP đầy đủ mà từng thành viên đã dùng khi làm việc trong workspace này (không gồm IP
    ở workspace khác của họ). Chỉ workspace công ty (Teams/Enterprise); admin không thấy IP
    của owner. Mỗi lần xem ghi sự kiện `member.login_ips_viewed`."""
    if not is_company(admin.tenant):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "company_plan_required")
    rows = session.execute(select(User, Membership)
                           .join(Membership, Membership.user_id == User.id)
                           .where(Membership.tenant_id == admin.tenant.id)
                           .order_by(Membership.created_at)).all()
    visible = [(u, m) for u, m in rows if can_manage_member(admin.role, m.role)
               or u.id == admin.user.id]
    by_user = member_ips(session, admin.tenant.id, [u.id for u, _ in visible], now())
    members = [MemberIpsOut(user=AuditUserOut(id=u.id, email=u.email, name=u.name),
                            role=workspace_role(m.role), is_active=m.is_active and u.is_active,
                            items=[MemberIpOut(ip=i.ip, first_seen_at=i.first_seen_at,
                                               last_seen_at=i.last_seen_at,
                                               user_agent=i.user_agent,
                                               session_active=i.session_active)
                                   for i in by_user.get(u.id, [])])
               for u, m in visible]
    record(session, "member.login_ips_viewed", tenant_id=admin.tenant.id,
           actor_id=admin.user.id, details={"members": len(members)}, ip=client_ip(request))
    session.commit()
    return WorkspaceLoginIpsOut(retention_days=get_settings().login_ip_retention_days,
                                members=members, hidden_owners=len(rows) - len(visible))


def _audit_user(user: User | None) -> AuditUserOut | None:
    return AuditUserOut(id=user.id, email=user.email, name=user.name) if user else None


def _audit_out(row: AuditRow, *, show_ip: bool) -> AuditEventOut:
    e = row.event
    return AuditEventOut(id=e.id, action=e.action, created_at=e.created_at,
                         actor=_audit_user(row.actor), target=_audit_user(row.target),
                         details=dict(e.details or {}), ip=e.ip if show_ip else None)


def audit_ip_rule(session: Session, admin: Principal) -> Callable[[AuditEvent], bool]:
    """Hàm quyết định IP của từng sự kiện có hiện cho `admin` không (auth/audit.py::ip_visible).
    Workspace hợp tác (Teams) không cho chủ nhà xem IP của thành viên, kể cả trong nhật ký."""
    if not is_company(admin.tenant):
        return lambda _e: False
    owners = owner_ids(session, admin.tenant.id)
    viewer_is_owner = admin.role == OWNER
    return lambda e: ip_visible(e, viewer_is_owner=viewer_is_owner, owners=owners)


LimitParam = Query(default=50, ge=1, le=MAX_PAGE)
BeforeParam = Query(default=None)
ActionParam = Query(default=None)


@router.get("/audit")
def audit(session: SessionDep, admin: AdminDep, limit: int = LimitParam,
          before: uuid.UUID | None = BeforeParam,
          action: AuditAction | None = ActionParam) -> AuditPage:
    """Nhật ký hoạt động của workspace đang chọn, mới nhất trước. Phân trang bằng `before`
    (id sự kiện cuối của trang trước, lấy từ `next_before`)."""
    rows = list_events(session, admin.tenant.id, limit=limit, before=before, action=action)
    show_ip = audit_ip_rule(session, admin)
    items = [_audit_out(r, show_ip=show_ip(r.event)) for r in rows]
    return AuditPage(items=items, next_before=items[-1].id if len(items) == limit else None)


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
    record(session, "invite.created", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"email": inv.email, "role": inv.role}, ip=client_ip(request))
    session.commit()
    sent = send_invite(session, mailer, inv, raw, admin.user)
    return InviteCreated(**_invite_out(inv).model_dump(), link=invite_link(raw), email_sent=sent)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invite(invite_id: uuid.UUID, request: Request, session: SessionDep,
                  admin: AdminDep) -> Response:
    if not revoke_invite(session, admin.tenant.id, invite_id):
        raise NotFoundError("invite")
    inv = session.get(Invite, invite_id)  # revoke_invite đã kiểm tra thuộc workspace này
    assert inv is not None
    record(session, "invite.revoked", tenant_id=admin.tenant.id, actor_id=admin.user.id,
           details={"email": inv.email, "role": inv.role}, ip=client_ip(request))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
