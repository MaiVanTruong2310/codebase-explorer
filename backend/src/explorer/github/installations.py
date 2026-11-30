"""Gắn installation GitHub App vào workspace và tìm installation đọc được một repo.

Thiết kế: docs/design/github-private-repos-plan.md. Chỉ nhận tài khoản cá nhân: installation
phải có `account.type = 'User'` và `account.id` trùng id GitHub của người đang gắn. Organization
làm sau (cần admin của org duyệt và quyền theo team).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..store.models import GitHubInstallation, Repo
from .app_auth import GitHubApp, InstallationGoneError, InstallationRepo, UserInstallation


@dataclass(frozen=True, slots=True)
class LinkResult:
    linked: list[GitHubInstallation]
    # Installation người dùng truy cập được nhưng không gắn: của organization, hoặc của
    # tài khoản GitHub khác.
    skipped: int


def link_installations(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID,
                       github_user_id: int, found: list[UserInstallation]) -> LinkResult:
    """Gắn các installation của chính tài khoản GitHub `github_user_id` vào workspace.
    Gắn lại installation đã có thì cập nhật login và trạng thái tạm ngưng."""
    linked: list[GitHubInstallation] = []
    skipped = 0
    for inst in found:
        if inst.account_type != "User" or inst.account_id != github_user_id:
            skipped += 1
            continue
        row = db.get(GitHubInstallation, (tenant_id, inst.id))
        if row is None:
            row = GitHubInstallation(tenant_id=tenant_id, installation_id=inst.id,
                                     account_id=inst.account_id,
                                     account_login=inst.account_login,
                                     account_type=inst.account_type, linked_by=user_id)
            db.add(row)
        row.account_login = inst.account_login
        row.suspended_at = (row.suspended_at or datetime.now(UTC)) if inst.suspended else None
        linked.append(row)
    db.flush()
    return LinkResult(linked, skipped)


def link_on_login(db: Session, app: GitHubApp, user_token: str, tenant_id: uuid.UUID,
                  user_id: uuid.UUID, github_user_id: int) -> list[GitHubInstallation]:
    """Đăng nhập bằng GitHub: dùng luôn token của lần đăng nhập để gắn các installation App
    của chính tài khoản đó vào workspace đang mở, để repo hiện ra mà không phải bấm "Kết nối
    GitHub" thêm lần nào. Cùng quy tắc với bước kết nối (`link_installations`). Người gọi
    kiểm tra quyền owner/admin. Trả các installation mới gắn (đã gắn từ trước thì không tính).

    Gọi GitHub trước khi ghi DB, nên lỗi mạng không để lại dữ liệu dở."""
    found = app.user_installations(user_token)
    before = {r.installation_id for r in tenant_installations(db, tenant_id)}
    result = link_installations(db, tenant_id, user_id, github_user_id, found)
    return [r for r in result.linked if r.installation_id not in before]


def has_active_installation(db: Session, tenant_id: uuid.UUID) -> bool:
    """Workspace có installation chưa tạm ngưng (đọc repo được)."""
    return db.scalar(select(GitHubInstallation.installation_id)
                     .where(GitHubInstallation.tenant_id == tenant_id,
                            GitHubInstallation.suspended_at.is_(None)).limit(1)) is not None


def tenant_installations(db: Session, tenant_id: uuid.UUID) -> list[GitHubInstallation]:
    return list(db.scalars(select(GitHubInstallation)
                           .where(GitHubInstallation.tenant_id == tenant_id)
                           .order_by(GitHubInstallation.created_at)))


def has_installation(db: Session, tenant_id: uuid.UUID) -> bool:
    return db.scalar(select(GitHubInstallation.installation_id)
                     .where(GitHubInstallation.tenant_id == tenant_id).limit(1)) is not None


def find_repo_access(db: Session, app: GitHubApp, tenant_id: uuid.UUID, owner: str,
                     name: str) -> tuple[int, InstallationRepo] | None:
    """Installation của workspace đọc được `owner/name`, kèm thông tin repo; None nếu không
    installation nào đọc được. Thử installation của đúng chủ repo trước để đỡ gọi API."""
    rows = [r for r in tenant_installations(db, tenant_id) if r.suspended_at is None]
    rows.sort(key=lambda r: r.account_login.lower() != owner.lower())
    for row in rows:
        try:
            found = app.find_repository(row.installation_id, owner, name)
        except InstallationGoneError:
            continue
        if found is not None:
            return row.installation_id, found
    return None


def remove_installation(db: Session, installation_id: int,
                        tenant_id: uuid.UUID | None = None) -> list[GitHubInstallation]:
    """Gỡ installation khỏi workspace `tenant_id`, hoặc khỏi mọi workspace (None: App bị gỡ
    trên GitHub). Đồ thị của repo đã quét được giữ; repo chỉ không quét lại hay đọc code được
    nữa. Trả các dòng đã gỡ."""
    query = select(GitHubInstallation).where(
        GitHubInstallation.installation_id == installation_id)
    if tenant_id is not None:
        query = query.where(GitHubInstallation.tenant_id == tenant_id)
    rows = list(db.scalars(query))
    for row in rows:
        db.delete(row)
    db.flush()
    return rows


def set_suspended(db: Session, installation_id: int, suspended: bool) -> None:
    rows = db.scalars(select(GitHubInstallation)
                      .where(GitHubInstallation.installation_id == installation_id))
    for row in rows:
        row.suspended_at = datetime.now(UTC) if suspended else None
    db.flush()


def repos_by_github_id(db: Session, tenant_id: uuid.UUID) -> dict[int, Repo]:
    """Repo đã thêm vào workspace theo id GitHub, để danh sách repo đánh dấu repo đã thêm."""
    rows = db.scalars(select(Repo).where(Repo.tenant_id == tenant_id,
                                         Repo.github_repo_id.is_not(None)))
    return {r.github_repo_id: r for r in rows if r.github_repo_id is not None}
