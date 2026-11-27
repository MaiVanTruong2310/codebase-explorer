"""Phân quyền: vai trò trong tenant và quyền xem repo theo `repos.access_mode`.

- Admin thấy mọi repo của tenant mình.
- `tenant`: mọi thành viên của tenant thấy.
- `manual`: chỉ user có dòng `repo_access` của repo đó.
- `github`: cách C (quyền theo GitHub) chưa làm, nên hiện chỉ admin thấy. Không ai được thấy
  nhiều hơn quyền trên GitHub; xem docs/design/auth-and-access.md mục 3.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, exists, or_, true

from ..store.models import Repo, RepoAccess

if TYPE_CHECKING:  # tránh import vòng: tenancy dùng module này
    from ..tenancy.context import TenantContext

ADMIN = "admin"


def is_admin(ctx: TenantContext) -> bool:
    return ctx.role == ADMIN


def repo_visible(ctx: TenantContext) -> ColumnElement[bool]:
    """Điều kiện SQL trên bảng `repos` (ngoài điều kiện tenant, do caller thêm)."""
    if is_admin(ctx):
        return true()
    granted = exists().where(RepoAccess.tenant_id == Repo.tenant_id,
                             RepoAccess.repo_id == Repo.id,
                             RepoAccess.user_id == ctx.user_id,
                             RepoAccess.source == "manual")
    return or_(Repo.access_mode == "tenant", and_(Repo.access_mode == "manual", granted))
