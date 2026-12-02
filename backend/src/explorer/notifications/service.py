"""Thông báo trong console: sinh từ sự kiện nhật ký, đọc, đánh dấu đã đọc, xoá.

Quy tắc:

- Thông báo sinh trong `auth/audit.py::record`, cùng giao dịch với sự kiện nhật ký: thao
  tác bị rollback thì thông báo cũng mất. `from_audit` chỉ `db.add`, không commit.
- Chỉ một số sự kiện sinh thông báo (`RULES`). Mỗi luật nói ai nhận: người bị tác động
  (`target`), người đã gửi lời mời (`inviter`) hoặc owner/admin đang hoạt động của workspace
  (`managers`).
- Không báo cho người tự làm với chính mình, trừ thông báo bảo mật của tài khoản (đổi mật
  khẩu, MFA): kẻ giữ phiên bị lộ có thể là người làm, nên chủ tài khoản vẫn cần thấy.
- Không lưu câu chữ. `params` chỉ giữ các khoá được liệt kê trong luật (lấy từ `details`
  của sự kiện) và tên người làm, không giữ IP, token hay mật khẩu.
- Giữ tối đa `MAX_PER_USER` dòng mới nhất và `RETENTION` ngày cho mỗi người; dòng cũ được
  xoá lúc tạo thông báo mới cho người đó, không cần job chạy nền.
- Thông báo gắn với người nhận, không với workspace đang chọn: người bị gỡ khỏi workspace
  vẫn đọc được thông báo "bạn đã bị gỡ". Xoá workspace thì xoá thông báo của nó.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal, get_args

from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..auth.rbac import MANAGER_ROLES
from ..store.models import AuditEvent, Membership, Notification, Tenant, User

NotificationKind = Literal[
    # Thành viên (người bị tác động)
    "member.role_changed",
    "member.deactivated",
    "member.reactivated",
    "member.removed",
    "repo.access_granted",
    # Người gửi lời mời biết lời mời đã được nhận
    "invite.accepted",
    # Gói (owner/admin)
    "billing.plan_request_approved",
    "billing.plan_request_rejected",
    "workspace.plan_expired",
    # Bảo mật tài khoản (báo cả khi tự làm)
    "account.password_changed",
    "account.password_reset",
    "account.mfa_enabled",
    "account.mfa_disabled",
    "account.mfa_recovery_used",
]
NOTIFICATION_KINDS: tuple[NotificationKind, ...] = get_args(NotificationKind)

Recipients = Literal["target", "inviter", "managers"]

MAX_PER_USER = 200
RETENTION = timedelta(days=90)
MAX_PAGE = 50


@dataclass(frozen=True, slots=True)
class Rule:
    recipients: Recipients
    # Khoá của `details` được chép sang `params`.
    keep: tuple[str, ...] = ()
    # Báo cả khi người làm chính là người nhận.
    allow_self: bool = False


RULES: Mapping[NotificationKind, Rule] = {
    "member.role_changed": Rule("target", ("from", "to")),
    "member.deactivated": Rule("target"),
    "member.reactivated": Rule("target"),
    "member.removed": Rule("target"),
    "repo.access_granted": Rule("target", ("name", "role", "repo_id")),
    "invite.accepted": Rule("inviter", ("email", "role")),
    "billing.plan_request_approved": Rule("managers", ("from", "to", "kind")),
    "billing.plan_request_rejected": Rule("managers", ("from", "to", "kind", "note")),
    "workspace.plan_expired": Rule("managers", ("from", "to")),
    "account.password_changed": Rule("target", allow_self=True),
    "account.password_reset": Rule("target", allow_self=True),
    "account.mfa_enabled": Rule("target", allow_self=True),
    "account.mfa_disabled": Rule("target", allow_self=True),
    "account.mfa_recovery_used": Rule("target", allow_self=True),
}


def rule_for(action: str) -> Rule | None:
    return RULES.get(action)  # type: ignore[call-overload]


def pick_params(details: Mapping[str, Any], keep: tuple[str, ...]) -> dict[str, Any]:
    """Chỉ giữ các khoá được phép và có giá trị."""
    return {k: details[k] for k in keep if details.get(k) is not None}


def _as_uuid(value: object) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        try:
            return uuid.UUID(value)
        except ValueError:
            return None
    return None


def _recipients(db: Session, event: AuditEvent, rule: Rule) -> list[uuid.UUID]:
    if rule.recipients == "target":
        ids = [event.target_user_id] if event.target_user_id else []
    elif rule.recipients == "inviter":
        inviter = _as_uuid((event.details or {}).get("invited_by"))
        ids = [inviter] if inviter else []
    else:
        if event.tenant_id is None:
            return []
        ids = list(db.scalars(
            select(Membership.user_id)
            .where(Membership.tenant_id == event.tenant_id,
                   Membership.role.in_(MANAGER_ROLES),
                   Membership.is_active.is_(True))
            .order_by(Membership.user_id)))
    if not rule.allow_self and event.actor_user_id is not None:
        ids = [i for i in ids if i != event.actor_user_id]
    return list(dict.fromkeys(ids))


def _actor_name(db: Session, actor_id: uuid.UUID | None) -> str | None:
    if actor_id is None:
        return None
    actor = db.get(User, actor_id)
    if actor is None:
        return None
    return actor.name or actor.email


def _prune(db: Session, user_id: uuid.UUID) -> None:
    """Xoá dòng quá hạn và dòng vượt `MAX_PER_USER - 1` (chừa chỗ cho thông báo sắp thêm)."""
    db.execute(delete(Notification)
               .where(Notification.user_id == user_id,
                      Notification.created_at < func.now() - RETENTION)
               .execution_options(synchronize_session=False))
    overflow = (select(Notification.id)
                .where(Notification.user_id == user_id)
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .offset(MAX_PER_USER - 1))
    db.execute(delete(Notification)
               .where(Notification.id.in_(overflow.scalar_subquery()))
               .execution_options(synchronize_session=False))


def from_audit(db: Session, event: AuditEvent) -> list[Notification]:
    """Sinh thông báo cho sự kiện vừa ghi (không commit). Sự kiện không có luật thì bỏ qua."""
    rule = rule_for(event.action)
    if rule is None:
        return []
    recipients = _recipients(db, event, rule)
    if not recipients:
        return []
    params = pick_params(event.details or {}, rule.keep)
    actor = _actor_name(db, event.actor_user_id)
    if actor is not None and event.actor_user_id not in recipients:
        params["actor"] = actor
    created = []
    for user_id in recipients:
        _prune(db, user_id)
        note = Notification(user_id=user_id, tenant_id=event.tenant_id, kind=event.action,
                            params=dict(params))
        db.add(note)
        created.append(note)
    return created


@dataclass(frozen=True, slots=True)
class NotificationRow:
    note: Notification
    tenant_name: str | None


def list_for(db: Session, user_id: uuid.UUID, *, limit: int = 20,
             before: uuid.UUID | None = None,
             unread_only: bool = False) -> list[NotificationRow]:
    """Thông báo của một người, mới nhất trước. `before` là id dòng cuối trang trước; id
    không thuộc người này thì coi như không có và trả trang đầu."""
    query = (select(Notification, Tenant.name)
             .outerjoin(Tenant, Tenant.id == Notification.tenant_id)
             .where(Notification.user_id == user_id))
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    if before is not None:
        cursor = db.execute(select(Notification.created_at, Notification.id)
                            .where(Notification.user_id == user_id,
                                   Notification.id == before)).first()
        if cursor is not None:
            query = query.where(tuple_(Notification.created_at, Notification.id)
                                < tuple_(cursor[0], cursor[1]))
    query = (query.order_by(Notification.created_at.desc(), Notification.id.desc())
             .limit(max(1, min(limit, MAX_PAGE))))
    return [NotificationRow(n, name) for n, name in db.execute(query).all()]


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(select(func.count())
                     .select_from(Notification)
                     .where(Notification.user_id == user_id,
                            Notification.read_at.is_(None))) or 0


def mark_read(db: Session, user_id: uuid.UUID, note_id: uuid.UUID) -> bool:
    """Đánh dấu đã đọc. False khi thông báo không tồn tại hoặc của người khác. Đã đọc rồi
    thì giữ thời điểm đọc cũ."""
    result: CursorResult[Any] = db.execute(  # type: ignore[assignment]
        update(Notification)
        .where(Notification.id == note_id, Notification.user_id == user_id)
        .values(read_at=func.coalesce(Notification.read_at, func.now()))
        .execution_options(synchronize_session=False))
    return bool(result.rowcount)


def mark_all_read(db: Session, user_id: uuid.UUID) -> int:
    result: CursorResult[Any] = db.execute(  # type: ignore[assignment]
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=func.now())
        .execution_options(synchronize_session=False))
    return int(result.rowcount)


def delete_one(db: Session, user_id: uuid.UUID, note_id: uuid.UUID) -> bool:
    result: CursorResult[Any] = db.execute(  # type: ignore[assignment]
        delete(Notification)
        .where(Notification.id == note_id, Notification.user_id == user_id)
        .execution_options(synchronize_session=False))
    return bool(result.rowcount)
