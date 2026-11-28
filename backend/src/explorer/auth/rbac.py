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
- `manual`: chỉ user có dòng `repo_access` của repo đó.
- `github`: cách C (quyền theo GitHub) chưa làm, nên hiện chỉ owner/admin thấy. Không ai được
  thấy nhiều hơn quyền trên GitHub; xem docs/design/auth-and-access.md mục 3.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, exists, or_, true

from ..store.models import Repo, RepoAccess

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


def can_rescan(ctx: TenantContext, repo_role: str | None) -> bool:
    """Được quét lại một repo mình đã thấy không. `repo_role`: `repo_access.role` của user
    trên repo đó (None nếu không có dòng)."""
    return is_admin(ctx) or ctx.role == DEVELOPER or repo_role == MAINTAINER


def repo_visible(ctx: TenantContext) -> ColumnElement[bool]:
    """Điều kiện SQL trên bảng `repos` (ngoài điều kiện tenant, do caller thêm)."""
    if is_admin(ctx):
        return true()
    granted = exists().where(RepoAccess.tenant_id == Repo.tenant_id,
                             RepoAccess.repo_id == Repo.id,
                             RepoAccess.user_id == ctx.user_id,
                             RepoAccess.source == "manual")
    return or_(Repo.access_mode == "tenant", and_(Repo.access_mode == "manual", granted))
