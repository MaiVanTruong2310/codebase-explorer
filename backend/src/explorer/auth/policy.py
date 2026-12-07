"""Chính sách bảo mật của công ty Enterprise và các chốt chặn truy cập theo hợp đồng.

`enforce_workspace_access` chạy ở mỗi request dùng dữ liệu workspace (api/deps.py::get_principal)
của workspace Enterprise:

- Hợp đồng hết hạn và hết ân hạn: 403 `contract_expired` (khoá chờ gia hạn, dữ liệu còn nguyên).
- Công ty bắt buộc MFA mà người dùng chưa bật: 403 `mfa_setup_required`. Đã bật nhưng phiên
  chưa qua bước nhập mã: thu hồi phiên, 401.
- Công ty đặt thời gian tối đa của phiên và phiên đã quá: thu hồi phiên, 401. Hạn này còn được
  kiểm ở mọi request (auth/sessions.py::resolve_session), kể cả API cấp tài khoản.

Các API cấp tài khoản (`/me`, đăng xuất, thiết lập MFA, đổi mật khẩu) không đi qua đây nên người
dùng vẫn tự khắc phục được. Riêng việc tự tắt MFA bị chặn khi công ty bắt buộc MFA
(`company_requires_mfa`).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..billing.contracts import tenant_contract_status
from ..store.models import AuthSession, Membership, Tenant, TenantPolicy, User, UserMfa
from . import mfa


def policy_of(db: Session, tenant_id: uuid.UUID) -> TenantPolicy | None:
    return db.get(TenantPolicy, tenant_id)


def mfa_missing(db: Session, tenant: Tenant, user: User) -> bool:
    """Công ty Enterprise bắt buộc MFA và người dùng chưa bật."""
    if tenant.plan != "enterprise" or not mfa.is_available():
        # Máy chủ không hỗ trợ MFA thì không ai thoả được yêu cầu: bỏ qua thay vì khoá cả công ty.
        return False
    policy = policy_of(db, tenant.id)
    return bool(policy and policy.require_mfa and not mfa.is_enabled(db, user.id))


def company_requires_mfa(db: Session, user: User) -> bool:
    """Tài khoản thuộc (là thành viên đang hoạt động, hoặc là tài khoản managed của) một công
    ty Enterprise bắt buộc MFA. Dùng để chặn tự tắt MFA (api/routers/mfa.py)."""
    if not mfa.is_available():
        return False
    member_of = select(Membership.tenant_id).where(Membership.user_id == user.id,
                                                   Membership.is_active.is_(True))
    stmt = (select(TenantPolicy.tenant_id)
            .join(Tenant, Tenant.id == TenantPolicy.tenant_id)
            .where(Tenant.plan == "enterprise", TenantPolicy.require_mfa.is_(True),
                   (TenantPolicy.tenant_id.in_(member_of)
                    | (TenantPolicy.tenant_id == user.managed_tenant_id)))
            .limit(1))
    return db.scalar(stmt) is not None


def members_without_mfa(db: Session, tenant_id: uuid.UUID) -> int:
    """Số thành viên đang hoạt động của workspace chưa bật MFA."""
    enabled = select(UserMfa.user_id).where(UserMfa.enabled_at.is_not(None))
    return db.scalar(select(func.count()).select_from(Membership)
                     .where(Membership.tenant_id == tenant_id, Membership.is_active.is_(True),
                            Membership.user_id.not_in(enabled))) or 0


def enforce_workspace_access(db: Session, tenant: Tenant, user: User,
                             session: AuthSession | None, at: datetime) -> None:
    if tenant.plan != "enterprise":
        return
    contract = tenant_contract_status(db, tenant, at)
    if contract is not None and contract.state == "expired":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "contract_expired")
    policy = policy_of(db, tenant.id)
    if policy is None:
        return
    if mfa_missing(db, tenant, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "mfa_setup_required")
    if (policy.require_mfa and mfa.is_available() and session is not None
            and session.mfa_verified_at is None):
        # Đã bật MFA nhưng phiên này chưa qua bước nhập mã: phiên tạo bằng mật khẩu đúng lúc
        # MFA đang được bật ở phiên khác (`revoke_all` chạy trước khi phiên này được ghi).
        session.revoked_at = at
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "phiên chưa qua xác thực 2 lớp, hãy đăng nhập lại")
    if (policy.session_max_hours is not None and session is not None
            and at - session.created_at > timedelta(hours=policy.session_max_hours)):
        session.revoked_at = at
        db.commit()  # lưu việc thu hồi trước khi trả lỗi
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "phiên đã hết hạn theo chính sách của công ty, hãy đăng nhập lại")
