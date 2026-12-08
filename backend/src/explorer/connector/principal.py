"""Người gọi MCP: từ access token ra một người trong một workspace, kiểm lại quyền ở mỗi request.

Token chỉ ghi "ai, workspace nào, scope nào" lúc cấp. Mọi thứ có thể đổi sau đó đều kiểm lại
như phiên web (api/deps.py::get_principal): tài khoản còn hoạt động và không phải đổi mật khẩu
tạm, membership còn hiệu lực (bị khoá hay bị gỡ khỏi workspace thì mất quyền ngay), chính sách
Enterprise (hợp đồng, MFA), hạn gói. Quyền xem từng repo do `tenancy.open_repo` kiểm khi gọi tool.

Không có tài khoản test thay cho token: thiếu hoặc sai token luôn là 401, kể cả khi chạy cục bộ
với `dev_auth_fallback`.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..auth.policy import enforce_workspace_access
from ..auth.sessions import now
from ..auth.workspaces import active_membership
from ..billing.contracts import limits_for
from ..billing.period import expire_if_due
from ..core.errors import PlanLimitError
from ..core.plans import PlanLimits, require_mcp
from ..store.models import User
from ..tenancy import TenantContext
from .oauth_store import family_expired, resolve_access, revoke_family, touch_access


class McpAuthError(Exception):
    """Token thiếu, sai, hết hạn, hoặc người dùng không còn quyền trong workspace: 401 để
    Claude làm mới token hoặc đăng nhập lại. `description` chỉ dùng cho header
    `WWW-Authenticate`, không lộ chi tiết tài khoản."""

    def __init__(self, description: str) -> None:
        super().__init__(description)
        self.description = description


@dataclass(frozen=True, slots=True)
class McpPrincipal:
    context: TenantContext
    plan: PlanLimits
    scopes: frozenset[str]
    tenant_name: str


def authenticate(db: Session, token: str) -> McpPrincipal:
    t = now()
    row = resolve_access(db, token, t)
    if row is None:
        raise McpAuthError("token không hợp lệ hoặc đã hết hạn")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active or user.must_change_password:
        raise McpAuthError("tài khoản không dùng được")
    current = active_membership(db, row.tenant_id, row.user_id)
    if current is None:
        raise McpAuthError("không còn quyền trong workspace này")
    try:
        # Phiên web (`AuthSession`) không có ở đây nên hạn phiên của công ty kiểm riêng ngay
        # dưới, theo tuổi của họ token.
        enforce_workspace_access(db, current.tenant, user, None, t)
    except HTTPException as exc:
        raise McpAuthError(str(exc.detail)) from exc
    if family_expired(db, user, row, t):
        # Công ty vừa siết `session_max_hours`: token đã cấp hết hiệu lực ngay như phiên web.
        revoke_family(db, row.family_id, t)
        db.commit()
        raise McpAuthError("kết nối đã quá thời hạn phiên của công ty")
    # Chỉ ghi lần dùng cuối khi đã qua mọi kiểm tra.
    expired = expire_if_due(db, current.tenant, t)
    plan = limits_for(db, current.tenant)
    if expired:
        db.commit()  # lưu việc hạ gói dù lần gọi này bị từ chối ngay dưới
    try:
        # Token cấp lúc workspace còn gói trả phí không sống sót sau khi hạ/hết hạn về Starter.
        require_mcp(plan)
    except PlanLimitError as exc:
        raise McpAuthError(str(exc)) from exc
    if touch_access(row, t):
        db.commit()
    return McpPrincipal(context=TenantContext.of(current.membership),
                        plan=plan,
                        scopes=frozenset(row.scope.split()),
                        tenant_name=current.tenant.name)
