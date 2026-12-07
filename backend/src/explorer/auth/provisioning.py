"""Admin công ty Enterprise cấp tài khoản cho nhân viên (docs/design/enterprise-plan.md).

Đây là **cách duy nhất** để nhân viên vào workspace Enterprise: lời mời bị tắt, tài khoản cá nhân
không tham gia được (`workspaces.add_member`). Mỗi tài khoản là tài khoản managed của công ty
(`auth/managed.py`) với mật khẩu tạm trả cho admin đúng một lần.

Số seat tính như mọi workspace (`auth/seats.py`, hạn mức theo hợp đồng). Mọi thao tác ghi nhật
ký của workspace; mật khẩu tạm không bao giờ vào nhật ký.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..core.errors import PlanLimitError
from ..store.models import INVITE_ROLES, Tenant, User
from . import mfa
from .accounts import AccountError
from .audit import record
from .email_flow import RESET, invalidate_tokens
from .managed import clamp_ttl, create_managed_account, issue_temp_password, ttl_hours_of
from .seats import ensure_seat_available
from .sessions import now, revoke_all
from .workspaces import add_member

ENTERPRISE_ONLY = "Chỉ gói Enterprise cấp được tài khoản cho nhân viên."


def require_enterprise(tenant: Tenant) -> None:
    if tenant.plan != "enterprise":
        raise PlanLimitError(ENTERPRISE_ONLY, tenant.plan)


def provision_member(db: Session, tenant: Tenant, actor: User, *, email: str, name: str,
                     job_title: str | None, role: str, ttl_hours: int | None,
                     ip: str | None) -> tuple[User, str, datetime]:
    """Tạo tài khoản managed, thêm vào workspace với `role`. Trả (tài khoản, mật khẩu tạm,
    hạn). `AccountError` khi email sai domain / đã có tài khoản / vai trò không hợp lệ;
    `PlanLimitError` khi hết seat. Không commit."""
    require_enterprise(tenant)
    if role not in INVITE_ROLES:
        raise AccountError("vai trò không hợp lệ")
    ensure_seat_available(db, tenant.id)  # khoá dòng tenant rồi đếm seat
    ttl = clamp_ttl(ttl_hours) if ttl_hours else ttl_hours_of(db, tenant.id)
    user, password, expires = create_managed_account(db, tenant, email=email, name=name,
                                                     ttl_hours=ttl, at=now())
    user.job_title = (job_title or "").strip()[:200] or None
    add_member(db, tenant.id, user, role)
    record(db, "member.account_created", tenant_id=tenant.id, actor_id=actor.id,
           target_id=user.id, details={"email": user.email, "role": role}, ip=ip)
    return user, password, expires


def reissue_member_password(db: Session, tenant: Tenant, actor: User, target: User, *,
                            ttl_hours: int | None,
                            ip: str | None) -> tuple[str, datetime]:
    """Cấp mật khẩu tạm mới cho tài khoản managed của công ty (quên mật khẩu, hoặc mật khẩu tạm
    hết hạn trước khi kích hoạt). Mật khẩu cũ mất hiệu lực và mọi phiên của tài khoản bị thu
    hồi. Không commit."""
    require_enterprise(tenant)
    if target.account_kind != "managed" or target.managed_tenant_id != tenant.id:
        raise AccountError("chỉ cấp lại mật khẩu cho tài khoản do công ty cấp")
    ttl = clamp_ttl(ttl_hours) if ttl_hours else ttl_hours_of(db, tenant.id)
    password, expires = issue_temp_password(target, ttl_hours=ttl, at=now())
    revoke_all(db, target.id)
    # Link "Quên mật khẩu" phát trước đó không được dùng để bỏ qua mật khẩu tạm mới.
    invalidate_tokens(db, target.id, RESET)
    record(db, "member.temp_password_issued", tenant_id=tenant.id, actor_id=actor.id,
           target_id=target.id, details={"email": target.email}, ip=ip)
    return password, expires


def reset_member_mfa(db: Session, tenant: Tenant, actor: User | None, target: User, *,
                     ip: str | None, reason: str | None = None) -> bool:
    """Gỡ xác thực 2 lớp của tài khoản managed của công ty khi nhân viên mất thiết bị và mã
    khôi phục. Mọi phiên và kết nối MCP bị thu hồi; nếu công ty bắt buộc MFA, lần đăng nhập
    sau người đó phải thiết lập lại trước khi vào workspace. `actor` None là Operator.

    Chỉ cho tài khoản do chính công ty cấp: tài khoản cá nhân là của người dùng, admin công ty
    gỡ MFA của nó thì thành chiếm tài khoản. False nếu tài khoản vốn chưa bật MFA. Không
    commit."""
    require_enterprise(tenant)
    if target.account_kind != "managed" or target.managed_tenant_id != tenant.id:
        raise AccountError("chỉ gỡ xác thực 2 lớp cho tài khoản do công ty cấp")
    if not mfa.disable(db, target.id):
        return False
    revoke_all(db, target.id)
    details: dict[str, object] = {"email": target.email}
    if actor is None:
        details["by"] = "operator"
    if reason:
        details["reason"] = reason
    record(db, "member.mfa_reset", tenant_id=tenant.id,
           actor_id=actor.id if actor else None, target_id=target.id, details=details, ip=ip)
    return True
