"""Workspace kiểu tổ chức của Supabase: một tài khoản thuộc nhiều workspace, chọn workspace
đang làm việc trong phiên, tạo workspace mới, đổi tên, rời và xoá.

- `GET /workspaces`, `POST /workspaces`, `POST /workspaces/{id}/switch`: chỉ cần đăng nhập
  (tài khoản chưa có workspace cũng gọi được).
- `PATCH /workspace`: owner/admin đổi tên workspace đang chọn (slug giữ nguyên để link cũ
  không gãy).
- `POST /workspace/leave`: rời workspace đang chọn; owner cuối cùng không rời được.
- `DELETE /workspace`: owner xoá workspace đang chọn, phải gõ lại đúng tên. Xoá luôn repo,
  đồ thị, lời mời và thành viên của workspace; tài khoản của thành viên vẫn còn.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status

from ...auth.accounts import AccountError
from ...auth.audit import record
from ...auth.sessions import revoke_mcp_access
from ...auth.workspaces import (
    WorkspaceError,
    active_membership,
    create_workspace,
    default_workspace,
    ensure_owner_remains,
    workspaces_of,
)
from ...billing.period import effective_plan
from ...core.errors import NotFoundError
from ..auth_schemas import (
    MeOut,
    WorkspaceCreate,
    WorkspaceDelete,
    WorkspaceOut,
    WorkspacePatch,
    workspace_role,
)
from ..deps import (
    Account,
    AccountDep,
    AdminDep,
    OwnerDep,
    PrincipalDep,
    SessionDep,
    client_ip,
)
from ..tenant_delete import delete_tenant
from .auth import GitHubAppDep
from .me import me_out

router = APIRouter(tags=["workspaces"])


def _switch(session: SessionDep, account: Account, tenant_id: uuid.UUID | None) -> MeOut:
    """Đặt workspace đang chọn của phiên và trả hồ sơ mới."""
    if account.session is not None:
        account.session.tenant_id = tenant_id
    session.commit()
    row = active_membership(session, tenant_id, account.user.id)
    return me_out(session, Account(account.user, account.session,
                                   row.tenant if row else None,
                                   row.membership if row else None))


@router.get("/workspaces")
def list_workspaces(session: SessionDep, account: AccountDep) -> list[WorkspaceOut]:
    current = account.tenant.id if account.tenant else None
    return [WorkspaceOut(id=r.tenant.id, name=r.tenant.name, slug=r.tenant.slug,
                         plan=effective_plan(r.tenant), role=workspace_role(r.membership.role),
                         current=r.tenant.id == current)
            for r in workspaces_of(session, account.user.id)]


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
def new_workspace(body: WorkspaceCreate, session: SessionDep, account: AccountDep) -> MeOut:
    """Tạo workspace mới (gói Starter), người tạo là owner, và chuyển phiên sang đó."""
    try:
        row = create_workspace(session, account.user, body.name)
    except AccountError as exc:
        session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _switch(session, account, row.tenant.id)


@router.post("/workspaces/{tenant_id}/switch")
def switch_workspace(tenant_id: uuid.UUID, session: SessionDep, account: AccountDep) -> MeOut:
    """Chuyển workspace đang chọn. Workspace không thuộc về mình trả 404."""
    if active_membership(session, tenant_id, account.user.id) is None:
        raise NotFoundError("workspace")
    if account.session is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "tài khoản test không có phiên đăng nhập")
    return _switch(session, account, tenant_id)


@router.patch("/workspace")
def rename_workspace(body: WorkspacePatch, request: Request, session: SessionDep,
                     admin: AdminDep) -> MeOut:
    old, new = admin.tenant.name, body.name.strip()[:200]
    admin.tenant.name = new
    if new != old:
        record(session, "workspace.renamed", tenant_id=admin.tenant.id,
               actor_id=admin.user.id, details={"from": old, "to": new},
               ip=client_ip(request))
    session.commit()
    return me_out(session, admin)


@router.post("/workspace/leave")
def leave_workspace(request: Request, session: SessionDep, principal: PrincipalDep) -> MeOut:
    """Rời workspace đang chọn rồi chuyển sang workspace khác (nếu còn)."""
    if principal.user.account_kind == "managed":
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "tài khoản do công ty cấp không tự rời công ty; nhờ admin công ty")
    try:
        ensure_owner_remains(session, principal.membership, remove=True)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"{exc}; trao vai trò owner cho người khác trước khi rời") from exc
    record(session, "member.left", tenant_id=principal.tenant.id, actor_id=principal.user.id,
           target_id=principal.user.id, details={"role": principal.role},
           ip=client_ip(request))
    session.delete(principal.membership)
    revoke_mcp_access(session, principal.user.id, principal.tenant.id)
    session.flush()
    account = Account(principal.user, principal.session, None, None)
    return _switch(session, account, default_workspace(session, principal.user.id))


@router.delete("/workspace", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(body: WorkspaceDelete, session: SessionDep, owner: OwnerDep,
                     app: GitHubAppDep) -> Response:
    """Xoá workspace cùng mọi dữ liệu (không hoàn tác). 409 khi còn repo đang quét."""
    if owner.tenant.plan == "enterprise":
        # Xoá công ty xoá luôn tài khoản của mọi nhân viên (họ không có workspace nào khác).
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "workspace Enterprise do Operator xoá; liên hệ Operator")
    if body.confirm_name.strip() != owner.tenant.name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "tên xác nhận không khớp")
    delete_tenant(session, owner.tenant.id, app)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
