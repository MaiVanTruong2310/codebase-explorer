"""Lời mời vào workspace do owner/admin tạo. Admin tự gửi link; chưa có dịch vụ email.

Link chứa token gốc, chỉ trả về một lần lúc tạo; DB lưu SHA-256. Lời mời gắn với email:

- Email chưa có tài khoản: người nhận tạo tài khoản (mật khẩu, GitHub hoặc Google) qua link.
- Email đã có tài khoản: người nhận đăng nhập đúng tài khoản đó rồi bấm tham gia
  (`join_invite`); một tài khoản thuộc được nhiều workspace.
- Chấp nhận bằng GitHub/Google: email đã xác minh ở nhà cung cấp phải trùng email lời mời.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import PlanLimitError
from ..core.plans import check_member_role, limits_of
from ..store.models import INVITE_ROLES, Invite, Membership, Tenant, User
from .accounts import AccountError, create_account, find_user_by_email, normalize_email
from .audit import record
from .seats import ensure_seat_available, lock_tenant
from .sessions import now
from .tokens import hash_token, new_token
from .workspaces import add_member

# Mã lỗi ổn định: giao diện hiện nút gửi lại thư xác minh.
EMAIL_UNVERIFIED = "email_unverified"


def invite_status(inv: Invite) -> str:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.revoked_at is not None:
        return "revoked"
    if inv.expires_at <= now():
        return "expired"
    return "pending"


def invite_link(raw_token: str) -> str:
    return f"{get_settings().app_base_url.rstrip('/')}/invite/{raw_token}"


def create_invite(db: Session, tenant_id: uuid.UUID, inviter: User, *, email: str, role: str,
                  name: str = "", job_title: str | None = None) -> tuple[str, Invite]:
    """Tạo lời mời mới; lời mời đang chờ cho cùng email bị thu hồi (link cũ hết hiệu lực).
    Mời được cả email đã có tài khoản, trừ khi tài khoản đó đã là thành viên."""
    if role not in INVITE_ROLES:
        raise AccountError("vai trò không hợp lệ")
    # Khoá tenant TRƯỚC mọi thao tác trên bảng invites (UPDATE bên dưới): nhận lời mời khoá tenant
    # rồi mới tới dòng lời mời; đảo thứ tự ở đây thì mời lại đồng thời với nhận lời mời cũ bị
    # deadlock. Thứ tự chung: tenant -> invite.
    locked = lock_tenant(db, tenant_id)
    plan = locked.plan if locked is not None else None
    if plan == "enterprise":
        # Nhân viên công ty chỉ vào bằng tài khoản do admin cấp (auth/provisioning.py).
        raise PlanLimitError("Workspace Enterprise không dùng lời mời: hãy cấp tài khoản cho "
                             "nhân viên ở trang Thành viên.", plan)
    if plan is not None:
        check_member_role(limits_of(plan), role)  # Teams chỉ mời được thành viên (developer)
    email = normalize_email(email)
    existing = find_user_by_email(db, email)
    if existing is not None and db.get(Membership, (tenant_id, existing.id)) is not None:
        raise AccountError("đã là thành viên")
    db.execute(update(Invite)
               .where(Invite.tenant_id == tenant_id, Invite.email == email,
                      Invite.accepted_at.is_(None), Invite.revoked_at.is_(None))
               .values(revoked_at=now()))
    # Sau khi thu hồi lời mời cũ cùng email: mời lại một người không tốn thêm seat.
    ensure_seat_available(db, tenant_id)
    raw, digest = new_token()
    inv = Invite(tenant_id=tenant_id, email=email, role=role, name=name.strip()[:200],
                 job_title=(job_title or "").strip()[:200] or None, token_hash=digest,
                 invited_by=inviter.id,
                 expires_at=now() + timedelta(days=get_settings().invite_ttl_days))
    db.add(inv)
    db.flush()
    return raw, inv


def list_invites(db: Session, tenant_id: uuid.UUID) -> list[Invite]:
    return list(db.scalars(select(Invite).where(Invite.tenant_id == tenant_id)
                           .order_by(Invite.created_at.desc())))


def revoke_invite(db: Session, tenant_id: uuid.UUID, invite_id: uuid.UUID) -> bool:
    result = db.execute(update(Invite)
                        .where(Invite.tenant_id == tenant_id, Invite.id == invite_id,
                               Invite.accepted_at.is_(None), Invite.revoked_at.is_(None))
                        .values(revoked_at=now()))
    return bool(result.rowcount)  # type: ignore[attr-defined]


def find_pending(db: Session, raw_token: str) -> tuple[Invite, Tenant] | None:
    """Lời mời còn hiệu lực ứng với token; None nếu sai, hết hạn, đã dùng hoặc bị thu hồi."""
    row = db.execute(select(Invite, Tenant).join(Tenant, Tenant.id == Invite.tenant_id)
                     .where(Invite.token_hash == hash_token(raw_token))).first()
    if row is None or invite_status(row[0]) != "pending":
        return None
    return row[0], row[1]


class InviteGoneError(AccountError):
    """Lời mời không còn hiệu lực (bị thu hồi, đã dùng hoặc hết hạn) lúc nhận."""


def _lock_still_pending(db: Session, inv: Invite) -> None:
    """Khoá dòng lời mời rồi kiểm lại còn hiệu lực. `find_pending` đọc không khoá, nên admin có
    thể thu hồi giữa lúc đó và lúc nhận; không kiểm lại thì người được mời vẫn vào được. Khoá
    cũng khiến `revoke_invite` đồng thời phải chờ rồi thấy `accepted_at` đã có và không thu hồi
    được (trả False)."""
    db.refresh(inv, with_for_update=True)
    if invite_status(inv) != "pending":
        raise InviteGoneError("lời mời không còn hiệu lực")


def accept_invite(db: Session, inv: Invite, *, name: str | None,
                  password: str | None) -> User:
    """Tạo tài khoản mới cho email của lời mời và thêm vào workspace. `password=None` khi
    chấp nhận qua GitHub/Google. Email đã có tài khoản thì phải đăng nhập rồi `join_invite`.
    `PlanLimitError` khi workspace đã hết seat (hạ gói sau khi mời)."""
    ensure_seat_available(db, inv.tenant_id, accepting=inv.id)
    _lock_still_pending(db, inv)
    user = create_account(db, email=inv.email, name=name or inv.name, password=password)
    user.job_title = inv.job_title
    add_member(db, inv.tenant_id, user, inv.role)
    _mark_accepted(db, inv, user, new_account=True)
    return user


def _mark_accepted(db: Session, inv: Invite, user: User, *, new_account: bool) -> None:
    inv.accepted_at = now()
    record(db, "invite.accepted", tenant_id=inv.tenant_id, actor_id=user.id,
           target_id=user.id,
           details={"email": inv.email, "role": inv.role, "new_account": new_account,
                    # Người nhận thông báo "lời mời đã được nhận" (notifications/service.py).
                    "invited_by": str(inv.invited_by) if inv.invited_by else None})
    db.flush()


def join_invite(db: Session, inv: Invite, user: User) -> None:
    """Tài khoản đã có (đang đăng nhập) nhận lời mời. Email tài khoản phải trùng email lời
    mời, để link bị lộ không cho người khác vào workspace."""
    if user.email.lower() != inv.email.lower():
        raise AccountError("lời mời gửi tới email khác")
    # Email chưa xác minh thì chưa chắc là chủ email: ai cũng đăng ký được bằng email người
    # khác rồi chờ lời mời gửi tới (xem auth/email_flow.py).
    if user.email_verified_at is None:
        raise AccountError(EMAIL_UNVERIFIED)
    ensure_seat_available(db, inv.tenant_id, accepting=inv.id)
    _lock_still_pending(db, inv)
    add_member(db, inv.tenant_id, user, inv.role)
    _mark_accepted(db, inv, user, new_account=False)


def has_account(db: Session, inv: Invite) -> bool:
    return find_user_by_email(db, inv.email) is not None
