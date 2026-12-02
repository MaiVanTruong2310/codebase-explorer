"""Truy cập dữ liệu của một repo trong phạm vi tenant.

Truy vấn đồ thị chỉ nhận `RepoScope`, và `RepoScope` chỉ được tạo qua `open_repo` sau khi
đã kiểm tra repo thuộc tenant của ngữ cảnh. Các truy vấn vẫn lọc thêm `tenant_id` ở mọi
bảng (phòng thủ nhiều lớp, và để dùng index ghép).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.rbac import repo_visible
from ..core.errors import NotFoundError
from ..store.models import Repo
from .context import TenantContext


@dataclass(frozen=True, slots=True)
class RepoScope:
    session: Session
    tenant_id: uuid.UUID
    repo_id: uuid.UUID
    repo: Repo


def open_repo(session: Session, ctx: TenantContext, repo_id: uuid.UUID) -> RepoScope:
    """Repo không có, thuộc tenant khác, hay user không có quyền xem đều trả cùng một lỗi."""
    repo = session.scalar(select(Repo).where(Repo.tenant_id == ctx.tenant_id,
                                             Repo.id == repo_id, repo_visible(ctx)))
    if repo is None:
        raise NotFoundError("repo")
    return RepoScope(session, ctx.tenant_id, repo.id, repo)


def list_repos(session: Session, ctx: TenantContext) -> list[Repo]:
    return list(session.scalars(select(Repo).where(Repo.tenant_id == ctx.tenant_id,
                                                   repo_visible(ctx))
                                .order_by(Repo.name)))


def count_repos(session: Session, ctx: TenantContext) -> int:
    """Số repo của cả tenant, kể cả repo user không có quyền xem (dùng cho hạn mức gói)."""
    return session.scalar(select(func.count()).select_from(Repo)
                          .where(Repo.tenant_id == ctx.tenant_id)) or 0


def find_repo_by_name(session: Session, ctx: TenantContext, name: str) -> Repo | None:
    """Tìm theo tên trong cả tenant, kể cả repo user không có quyền xem (dùng để chặn trùng
    tên khi thêm repo, việc chỉ admin làm)."""
    return session.scalar(select(Repo).where(Repo.tenant_id == ctx.tenant_id,
                                             Repo.name == name))


def create_repo(session: Session, ctx: TenantContext, name: str, source_path: str | None, *,
                source_url: str | None = None, source_ref: str | None = None,
                github_repo_id: int | None = None) -> Repo:
    """Nguồn là thư mục cục bộ (`source_path`) hoặc repo GitHub (`source_url`)."""
    if (source_path is None) == (source_url is None):
        raise ValueError("cần đúng một trong source_path và source_url")
    repo = Repo(tenant_id=ctx.tenant_id, name=name, source_path=source_path,
                source_url=source_url, source_ref=source_ref,
                github_repo_id=github_repo_id)
    session.add(repo)
    session.flush()
    return repo
