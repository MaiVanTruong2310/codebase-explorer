"""Nhật ký hoạt động: ghi và đọc sự kiện ở bảng `audit_events`.

Quy tắc:

- `record` chỉ thêm dòng vào phiên DB, không commit: sự kiện được lưu cùng giao dịch với
  thay đổi nó mô tả. Thay đổi bị rollback thì sự kiện cũng mất, nên nhật ký không ghi những
  việc không xảy ra.
- `details` chỉ chứa giá trị cần để đọc nhật ký (vai trò cũ/mới, email được mời, tên repo).
  Không ghi token, mật khẩu hay nội dung code.
- Sự kiện của workspace (`tenant_id` khác None) hiện cho owner/admin của workspace đó. Sự
  kiện của tài khoản (`tenant_id` None, ví dụ đổi mật khẩu) chưa có trang xem; vẫn ghi để
  tra cứu khi có sự cố.

Thư báo cho người bị tác động (bị đổi vai trò, bị khoá, bị gỡ, mật khẩu bị đổi) nằm ở
`auth/notify.py` và chỉ gửi sau khi commit. Thông báo trong console (chuông) sinh ngay trong
`record`, cùng giao dịch, theo luật ở `notifications/service.py`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, get_args

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session, aliased

from ..notifications import service as notifications
from ..store.models import AuditEvent, User

AuditAction = Literal[
    # Workspace
    "workspace.created",
    "workspace.renamed",
    "workspace.plan_changed",
    # Quá hạn chót gia hạn, tự về Starter (billing/period.py)
    "workspace.plan_expired",
    # Nâng gói qua chuyển khoản (billing/plan_requests.py); approved/rejected do Operator
    "billing.plan_requested",
    "billing.plan_request_cancelled",
    "billing.plan_request_approved",
    "billing.plan_request_rejected",
    # Thành viên
    "member.role_changed",
    "member.deactivated",
    "member.reactivated",
    "member.removed",
    "member.left",
    "member.login_ips_viewed",  # owner/admin mở danh sách IP thành viên (auth/login_ips.py)
    # Workspace Enterprise: admin cấp tài khoản và mật khẩu tạm (auth/provisioning.py)
    "member.account_created",
    "member.temp_password_issued",
    # Lời mời
    "invite.created",
    "invite.revoked",
    "invite.accepted",
    # Repo
    "repo.added",
    "repo.rescanned",
    "repo.deleted",
    "repo.access_mode_changed",
    "repo.access_granted",
    "repo.access_revoked",
    # Nhóm thành viên và xuất nhật ký (Enterprise, api/routers/admin_access.py)
    "group.created",
    "group.updated",
    "group.deleted",
    "group.member_added",
    "group.member_removed",
    "group.repo_granted",
    "group.repo_revoked",
    "audit.exported",
    # Chính sách bảo mật và domain công ty (Enterprise, api/routers/admin_access.py)
    "workspace.policy_changed",
    "domain.added",
    "domain.verified",
    "domain.removed",
    # GitHub App
    "github.connected",
    "github.disconnected",
    # Tài khoản (tenant_id None)
    "account.password_changed",
    "account.password_reset",
    "account.reclaimed",
    "account.mfa_enabled",
    "account.mfa_disabled",
    "account.mfa_recovery_used",
    "account.mfa_recovery_regenerated",
    "account.mfa_challenge_locked",
    # Nền tảng (Operator, tenant_id và actor đều None)
    "platform.maintenance_enabled",
    "platform.maintenance_disabled",
    "platform.billing_payee_updated",
    "platform.billing_payee_cleared",
    "platform.operator_login",
    "platform.operator_login_failed",
    "platform.operator_logout",
    "platform.pricing_published",
    # Công ty Enterprise do Operator cấp (api/routers/ops_companies.py); gắn với workspace
    "platform.tenant_provisioned",
    "platform.contract_updated",
    "platform.owner_reissued",
    "platform.tenant_deleted",  # tenant_id None vì workspace đã bị xoá
]
AUDIT_ACTIONS: tuple[AuditAction, ...] = get_args(AuditAction)

MAX_PAGE = 100


def record(db: Session, action: AuditAction, *, tenant_id: uuid.UUID | None = None,
           actor_id: uuid.UUID | None = None, target_id: uuid.UUID | None = None,
           details: dict[str, Any] | None = None, ip: str | None = None) -> AuditEvent:
    """Thêm một sự kiện vào giao dịch hiện tại (không commit). `ip` "-" (không rõ) lưu
    thành None."""
    event = AuditEvent(tenant_id=tenant_id, actor_user_id=actor_id, target_user_id=target_id,
                       action=action, details=dict(details or {}),
                       ip=ip if ip and ip != "-" else None)
    db.add(event)
    # Thông báo trong console sinh cùng giao dịch, theo luật ở notifications/service.py.
    notifications.from_audit(db, event)
    return event


@dataclass(frozen=True, slots=True)
class AuditRow:
    event: AuditEvent
    actor: User | None
    target: User | None


def list_events(db: Session, tenant_id: uuid.UUID, *, limit: int = 50,
                before: uuid.UUID | None = None,
                action: str | None = None) -> list[AuditRow]:
    """Sự kiện của workspace, mới nhất trước. `before` là id sự kiện cuối của trang trước
    (phân trang theo (created_at, id)); id không thuộc workspace này thì coi như không có
    và trả trang đầu, không lộ sự kiện của workspace khác."""
    actor = aliased(User)
    target = aliased(User)
    query = (select(AuditEvent, actor, target)
             .outerjoin(actor, actor.id == AuditEvent.actor_user_id)
             .outerjoin(target, target.id == AuditEvent.target_user_id)
             .where(AuditEvent.tenant_id == tenant_id))
    if action is not None:
        query = query.where(AuditEvent.action == action)
    if before is not None:
        cursor = db.execute(select(AuditEvent.created_at, AuditEvent.id)
                            .where(AuditEvent.tenant_id == tenant_id,
                                   AuditEvent.id == before)).first()
        if cursor is not None:
            created_at: datetime = cursor[0]
            query = query.where(tuple_(AuditEvent.created_at, AuditEvent.id)
                                < tuple_(created_at, cursor[1]))
    query = (query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
             .limit(max(1, min(limit, MAX_PAGE))))
    return [AuditRow(e, a, t) for e, a, t in db.execute(query).all()]
