"""Workspace (tenant) và thành viên, theo mô hình tổ chức của Supabase: một tài khoản thuộc
nhiều workspace, mỗi workspace một vai trò (xem auth/rbac.py).

Quy tắc:

- Người tạo workspace là owner.
- Workspace luôn còn ít nhất một owner đang hoạt động: không hạ vai trò, khoá hay gỡ owner
  cuối cùng, và owner cuối cùng không rời được workspace.
- Mỗi phiên đăng nhập chọn một workspace (`sessions.tenant_id`); phiên mới mặc định vào
  workspace tham gia gần nhất còn hoạt động.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..billing.period import effective_plan
from ..core.plans import DEFAULT_PLAN, MAX_FREE_WORKSPACES
from ..store.models import Membership, Tenant, User
from .accounts import AccountError, unique_slug
from .audit import record
from .rbac import OWNER


class WorkspaceError(AccountError):
    """Lỗi người dùng sửa được; thông điệp hiển thị thẳng cho người dùng."""


@dataclass(frozen=True, slots=True)
class WorkspaceRow:
    tenant: Tenant
    membership: Membership


def create_workspace(db: Session, user: User, name: str) -> WorkspaceRow:
    """Tạo workspace mới (gói Starter), `user` là owner."""
    if user.account_kind == "managed":
        raise WorkspaceError("tài khoản do công ty cấp không tạo được workspace riêng")
    clean = name.strip()
    if len(clean) < 2:
        raise AccountError("tên workspace cần ít nhất 2 ký tự")
    # Khoá dòng user để hai yêu cầu tạo cùng lúc không cùng thấy "chưa có workspace miễn phí".
    db.execute(select(User.id).where(User.id == user.id).with_for_update()).all()
    free_owned = sum(1 for row in workspaces_of(db, user.id)
                     if row.membership.role == OWNER and effective_plan(row.tenant) == DEFAULT_PLAN)
    if free_owned >= MAX_FREE_WORKSPACES:
        raise WorkspaceError(
            f"mỗi tài khoản chỉ làm owner tối đa {MAX_FREE_WORKSPACES} workspace gói Starter "
            "(miễn phí); hãy nâng cấp workspace hiện có hoặc dùng workspace đó")
    tenant = Tenant(slug=unique_slug(db, clean), name=clean[:200])
    db.add(tenant)
    db.flush()
    membership = Membership(tenant_id=tenant.id, user_id=user.id, role=OWNER, is_active=True)
    db.add(membership)
    record(db, "workspace.created", tenant_id=tenant.id, actor_id=user.id,
           details={"name": tenant.name})
    db.flush()
    return WorkspaceRow(tenant, membership)


def membership_of(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
    return db.get(Membership, (tenant_id, user_id))


def active_membership(db: Session, tenant_id: uuid.UUID | None,
                      user_id: uuid.UUID) -> WorkspaceRow | None:
    """Membership đang hoạt động của user ở workspace này; None nếu không có."""
    if tenant_id is None:
        return None
    row = db.execute(select(Membership, Tenant).join(Tenant, Tenant.id == Membership.tenant_id)
                     .where(Membership.tenant_id == tenant_id, Membership.user_id == user_id,
                            Membership.is_active.is_(True))).first()
    return WorkspaceRow(row[1], row[0]) if row else None


def workspaces_of(db: Session, user_id: uuid.UUID) -> list[WorkspaceRow]:
    """Các workspace user đang hoạt động trong đó, mới tham gia trước."""
    rows = db.execute(select(Membership, Tenant).join(Tenant, Tenant.id == Membership.tenant_id)
                      .where(Membership.user_id == user_id, Membership.is_active.is_(True))
                      .order_by(Membership.created_at.desc(), Tenant.name)).all()
    return [WorkspaceRow(t, m) for m, t in rows]


def default_workspace(db: Session, user_id: uuid.UUID) -> uuid.UUID | None:
    rows = workspaces_of(db, user_id)
    return rows[0].tenant.id if rows else None


def _lock_active_owners(db: Session, tenant_id: uuid.UUID) -> set[uuid.UUID]:
    """Khoá (FOR UPDATE) và trả các owner đang hoạt động của workspace.

    Hai yêu cầu cùng lúc (hai owner hạ quyền lẫn nhau) phải xếp hàng ở đây: yêu cầu sau chờ
    yêu cầu trước commit, rồi Postgres đọc lại dòng đã khoá (READ COMMITTED) và bỏ dòng không
    còn là owner. Nếu chỉ đếm không khoá, cả hai cùng thấy "còn 2 owner" và workspace mất hết
    owner. Postgres không cho FOR UPDATE cùng count(), nên lấy danh sách rồi đếm."""
    rows = db.scalars(select(Membership.user_id)
                      .where(Membership.tenant_id == tenant_id, Membership.role == OWNER,
                             Membership.is_active.is_(True))
                      .order_by(Membership.user_id)  # khoá theo cùng thứ tự, tránh deadlock
                      .with_for_update())
    return set(rows)


def ensure_owner_remains(db: Session, member: Membership, *, new_role: str | None = None,
                         deactivate: bool = False, remove: bool = False) -> None:
    """Chặn thay đổi làm workspace mất owner đang hoạt động cuối cùng. Phải gọi trong cùng
    giao dịch với thay đổi (khoá giữ tới khi commit)."""
    changes_owner = remove or deactivate or (new_role is not None and new_role != OWNER)
    if member.role != OWNER or not changes_owner:
        return
    owners = _lock_active_owners(db, member.tenant_id)
    # Dữ liệu trong bộ nhớ có thể cũ nếu yêu cầu khác vừa đổi dòng này: đọc lại sau khi khoá.
    db.refresh(member)
    if member.role != OWNER or not member.is_active:
        return
    if not owners - {member.user_id}:
        raise WorkspaceError("workspace phải còn ít nhất một owner")


def add_member(db: Session, tenant_id: uuid.UUID, user: User, role: str) -> Membership:
    """Thêm user vào workspace; đã là thành viên (kể cả đang bị khoá) thì báo lỗi."""
    if user.account_kind == "managed" and user.managed_tenant_id != tenant_id:
        raise WorkspaceError("tài khoản do công ty cấp không tham gia được workspace khác")
    if (user.account_kind != "managed"
            and db.scalar(select(Tenant.plan).where(Tenant.id == tenant_id)) == "enterprise"):
        raise WorkspaceError("workspace Enterprise chỉ nhận tài khoản do công ty cấp")
    if membership_of(db, tenant_id, user.id) is not None:
        raise WorkspaceError("tài khoản đã là thành viên của workspace này")
    membership = Membership(tenant_id=tenant_id, user_id=user.id, role=role, is_active=True)
    db.add(membership)
    db.flush()
    return membership
