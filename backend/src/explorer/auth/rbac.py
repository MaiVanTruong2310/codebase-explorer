"""Phân quyền: vai trò trong workspace (bảng memberships) và quyền xem repo theo
`repos.access_mode`.

Vai trò, theo mô hình tổ chức của Supabase:

| Vai trò | Quyền |
|---|---|
| owner | Mọi quyền của admin, cộng gói dịch vụ, trao/thu vai trò owner, xoá workspace |
| admin | Thành viên (trừ owner), lời mời, repo, quyền repo, tên workspace |
| developer | Xem repo theo `access_mode`, quét lại repo mình thấy (có giới hạn tần suất) |
| read_only | Chỉ xem repo theo `access_mode` |

Quyền trên một repo (`repo_access.role`): `maintainer` cho phép quét lại repo đó kể cả khi
vai trò workspace là read_only; `viewer` chỉ cấp quyền xem (repo ở chế độ `manual`).

Quét lại hiện chạy đồng bộ và tốn tài nguyên máy chủ, nên người không phải owner/admin bị
giới hạn tần suất (api/routers/repos.py). Khi có phát hiện bản mới (Giai đoạn 3c), quét lại
của developer chỉ mở khi repo có commit mới.

Repo:

- Owner và admin thấy mọi repo của workspace.
- `tenant`: mọi thành viên của workspace thấy.
- `manual`: chỉ user có dòng `repo_access` của repo đó, hoặc thuộc một nhóm được cấp quyền
  trên repo (`repo_group_access`, Enterprise). Repo mới của workspace Enterprise mặc định là
  `manual`: không ai ngoài owner/admin thấy cho tới khi được cấp.
- `github`: cách C (quyền theo GitHub) chưa làm, nên hiện chỉ owner/admin thấy. Không ai được
  thấy nhiều hơn quyền trên GitHub; xem docs/design/auth-and-access.md mục 3.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, exists, or_, select, true
from sqlalchemy.orm import Session

from ..store.models import MemberGroupMember, Repo, RepoAccess, RepoGroupAccess

if TYPE_CHECKING:  # tránh import vòng: tenancy dùng module này
    from ..tenancy.context import TenantContext

OWNER = "owner"
ADMIN = "admin"
DEVELOPER = "developer"
MANAGER_ROLES = (OWNER, ADMIN)
MAINTAINER = "maintainer"  # repo_access.role


def is_admin(ctx: TenantContext) -> bool:
    """Owner hoặc admin: quản lý thành viên, repo và cài đặt workspace."""
    return ctx.role in MANAGER_ROLES


def is_owner(ctx: TenantContext) -> bool:
    return ctx.role == OWNER


def can_manage_member(actor_role: str, target_role: str, new_role: str | None = None) -> bool:
    """Người có `actor_role` được đổi hay gỡ thành viên đang có `target_role` (sang
    `new_role` nếu đổi vai trò) không. Chỉ owner đụng được tới vai trò owner."""
    if actor_role == OWNER:
        return True
    if actor_role != ADMIN:
        return False
    return target_role != OWNER and new_role != OWNER


def can_rescan(ctx: TenantContext, repo_role: str | None, *,
               developers_rescan: bool = True) -> bool:
    """Được quét lại một repo mình đã thấy không. `repo_role`: quyền hiệu lực của user trên
    repo đó (`repo_role_of`; None nếu không có). `developers_rescan=False` (workspace
    Enterprise, `PlanLimits.members_can_rescan`): chỉ owner/admin và người có quyền maintainer
    trên repo; vai trò developer một mình không đủ."""
    if is_admin(ctx) or repo_role == MAINTAINER:
        return True
    return developers_rescan and ctx.role == DEVELOPER


def repo_role_of(db: Session, tenant_id: uuid.UUID, repo_id: uuid.UUID,
                 user_id: uuid.UUID) -> str | None:
    """Quyền hiệu lực của user trên repo: cao nhất trong quyền cấp riêng (`repo_access`) và
    quyền qua các nhóm của họ (`repo_group_access`); None nếu không có. maintainer > viewer."""
    direct = db.scalars(select(RepoAccess.role).where(
        RepoAccess.tenant_id == tenant_id, RepoAccess.repo_id == repo_id,
        RepoAccess.user_id == user_id, RepoAccess.source == "manual"))
    grouped = db.scalars(
        select(RepoGroupAccess.role)
        .join(MemberGroupMember, and_(MemberGroupMember.tenant_id == RepoGroupAccess.tenant_id,
                                      MemberGroupMember.group_id == RepoGroupAccess.group_id))
        .where(RepoGroupAccess.tenant_id == tenant_id, RepoGroupAccess.repo_id == repo_id,
               MemberGroupMember.user_id == user_id))
    roles = {*direct, *grouped}
    if MAINTAINER in roles:
        return MAINTAINER
    return "viewer" if roles else None


def repo_visible(ctx: TenantContext) -> ColumnElement[bool]:
    """Điều kiện SQL trên bảng `repos` (ngoài điều kiện tenant, do caller thêm)."""
    if is_admin(ctx):
        return true()
    granted = exists().where(RepoAccess.tenant_id == Repo.tenant_id,
                             RepoAccess.repo_id == Repo.id,
                             RepoAccess.user_id == ctx.user_id,
                             RepoAccess.source == "manual")
    via_group = exists().where(RepoGroupAccess.tenant_id == Repo.tenant_id,
                               RepoGroupAccess.repo_id == Repo.id,
                               MemberGroupMember.tenant_id == RepoGroupAccess.tenant_id,
                               MemberGroupMember.group_id == RepoGroupAccess.group_id,
                               MemberGroupMember.user_id == ctx.user_id)
    return or_(Repo.access_mode == "tenant",
               and_(Repo.access_mode == "manual", or_(granted, via_group)))
