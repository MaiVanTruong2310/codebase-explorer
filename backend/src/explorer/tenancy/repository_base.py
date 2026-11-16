"""Truy cập dữ liệu của một repo trong phạm vi tenant.

Truy vấn đồ thị chỉ nhận `RepoScope`, và `RepoScope` chỉ được tạo qua `open_repo` sau khi
đã kiểm tra repo thuộc tenant của ngữ cảnh. Các truy vấn vẫn lọc thêm `tenant_id` ở mọi
bảng (phòng thủ nhiều lớp, và để dùng index ghép).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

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
    repo = session.scalar(select(Repo).where(Repo.tenant_id == ctx.tenant_id,
                                             Repo.id == repo_id))
    if repo is None:
        raise NotFoundError("repo")
    return RepoScope(session, ctx.tenant_id, repo.id, repo)


def list_repos(session: Session, ctx: TenantContext) -> list[Repo]:
    return list(session.scalars(select(Repo).where(Repo.tenant_id == ctx.tenant_id)
                                .order_by(Repo.name)))


def find_repo_by_name(session: Session, ctx: TenantContext, name: str) -> Repo | None:
    return session.scalar(select(Repo).where(Repo.tenant_id == ctx.tenant_id,
                                             Repo.name == name))


def create_repo(session: Session, ctx: TenantContext, name: str, source_path: str) -> Repo:
    repo = Repo(tenant_id=ctx.tenant_id, name=name, source_path=source_path)
    session.add(repo)
    session.flush()
    return repo
