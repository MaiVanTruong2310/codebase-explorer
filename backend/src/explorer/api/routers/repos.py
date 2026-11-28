"""Repo: liệt kê, thêm (thư mục cục bộ hoặc repo GitHub công khai), quét lại, cây thư mục,
quyền xem repo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...analysis.discover import ScanLimits
from ...analysis.graph import ROOT_ID
from ...auth.audit import record
from ...auth.rbac import can_rescan, is_admin
from ...core.config import get_settings
from ...core.errors import NotFoundError
from ...core.plans import PlanLimits, check_new_repo
from ...github.tarball import parse_github_url, validate_ref
from ...store.models import Membership, Repo, RepoAccess
from ...store.queries import children
from ...tenancy import (
    TenantContext,
    count_repos,
    create_repo,
    find_repo_by_name,
    list_repos,
    open_repo,
)
from ...worker.scan_orchestrator import SCANNING, scan_repo
from ..auth_schemas import RepoAccessIn, RepoAccessOut, RepoPatch
from ..deps import (
    AdminDep,
    ContextDep,
    PlanDep,
    Principal,
    PrincipalDep,
    ScopeDep,
    SessionDep,
    client_ip,
)
from ..schemas import NodeOut, RepoCreate, RepoGitHubCreate, RepoOut

router = APIRouter(prefix="/repos", tags=["repos"])


def _scan_limits(plan: PlanLimits) -> ScanLimits:
    """Số file mỗi repo theo gói; các giới hạn khác (kích thước file) giữ mặc định."""
    return ScanLimits(max_files=plan.max_files)


@router.get("")
def get_repos(session: SessionDep, ctx: ContextDep) -> list[RepoOut]:
    """Chỉ các repo user được xem (xem explorer.auth.rbac)."""
    return [RepoOut.model_validate(r) for r in list_repos(session, ctx)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_repo(body: RepoCreate, request: Request, session: SessionDep, admin: AdminDep,
             plan: PlanDep) -> RepoOut:
    """Thêm một thư mục trên máy chạy backend và quét ngay (đồng bộ). Chỉ admin: thao tác
    này đọc thư mục bất kỳ trên máy chủ.

    Lần quét đầu lỗi thì xóa repo vừa tạo (chưa có đồ thị nào) rồi trả lỗi, để người dùng
    sửa thư mục và thêm lại cùng tên. Giữ lại thì repo kẹt ở trạng thái `failed`: không mở
    được vì chưa có đồ thị, và thêm lại bị 409.

    Gói của workspace giới hạn số repo (403) và số file mỗi repo (422 khi quét).
    """
    ctx = admin.context
    if not get_settings().local_scan_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "quét thư mục cục bộ đang tắt")
    check_new_repo(plan, count_repos(session, ctx))
    path = Path(body.path).expanduser()
    if not path.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "đường dẫn không phải thư mục")
    path = path.resolve()
    name = body.name or path.name
    _ensure_name_free(session, ctx, name)
    repo = create_repo(session, ctx, name, str(path))
    return _scan_new(session, admin, repo, plan, client_ip(request))


@router.post("/github", status_code=status.HTTP_201_CREATED)
def add_github_repo(body: RepoGitHubCreate, request: Request, session: SessionDep,
                    admin: AdminDep, plan: PlanDep) -> RepoOut:
    """Thêm một repo GitHub công khai và quét ngay (đồng bộ), giống `add_repo`. Chỉ admin,
    và theo hạn mức gói của workspace như `add_repo`.

    Chỉ lưu URL đã chuẩn hoá (không có thông tin đăng nhập) và nhánh/tag. Repo lớn có thể
    quét lâu hơn timeout của proxy; khi đó cần hàng đợi (làm sau).
    """
    ctx = admin.context
    if not get_settings().github_scan_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "quét repo GitHub đang tắt")
    check_new_repo(plan, count_repos(session, ctx))
    source = parse_github_url(body.url)
    ref = validate_ref(body.ref) if body.ref is not None else None
    name = body.name or source.name
    _ensure_name_free(session, ctx, name)
    repo = create_repo(session, ctx, name, None, source_url=source.url, source_ref=ref)
    return _scan_new(session, admin, repo, plan, client_ip(request))


def _ensure_name_free(session: Session, ctx: TenantContext, name: str) -> None:
    if find_repo_by_name(session, ctx, name) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "đã có repo cùng tên")


def _scan_new(session: Session, admin: Principal, repo: Repo, plan: PlanLimits,
              ip: str) -> RepoOut:
    """Quét lần đầu repo vừa tạo. Lỗi thì xóa repo (chưa có đồ thị nào) rồi ném lại. Chỉ
    ghi sự kiện `repo.added` khi quét thành công (repo thật sự được giữ lại). Không ghi đường
    dẫn trên máy chủ vào nhật ký."""
    ctx = admin.context
    session.commit()
    try:
        scan_repo(session, open_repo(session, ctx, repo.id), _scan_limits(plan))
    except Exception:
        # scan_repo đã rollback phần đồ thị và commit trạng thái failed; xóa luôn repo.
        session.delete(repo)
        session.commit()
        raise
    details = {"repo_id": str(repo.id), "name": repo.name,
               "source": "github" if repo.source_url else "local"}
    if repo.source_url:
        details["url"] = repo.source_url
    record(session, "repo.added", tenant_id=ctx.tenant_id, actor_id=admin.user.id,
           details=details, ip=ip)
    session.commit()
    return RepoOut.model_validate(repo)


@router.get("/{repo_id}")
def get_repo(scope: ScopeDep) -> RepoOut:
    return RepoOut.model_validate(scope.repo)


@router.patch("/{repo_id}")
def patch_repo(body: RepoPatch, request: Request, scope: ScopeDep, session: SessionDep,
               admin: AdminDep) -> RepoOut:
    """Đổi chế độ quyền xem: `tenant` (mọi thành viên) hoặc `manual` (chỉ người được cấp)."""
    old = scope.repo.access_mode
    scope.repo.access_mode = body.access_mode
    if body.access_mode != old:
        record(session, "repo.access_mode_changed", tenant_id=scope.tenant_id,
               actor_id=admin.user.id,
               details={"repo_id": str(scope.repo_id), "name": scope.repo.name, "from": old,
                        "to": body.access_mode}, ip=client_ip(request))
    session.commit()
    return RepoOut.model_validate(scope.repo)


@router.post("/{repo_id}/scan")
def rescan(request: Request, scope: ScopeDep, session: SessionDep, principal: PrincipalDep,
           plan: PlanDep) -> RepoOut:
    """Quét lại theo gói hiện tại: repo vượt số file của gói thì quét lỗi (422) nhưng đồ thị
    của lần quét thành công trước vẫn giữ nguyên để xem.

    Owner, admin, developer, và maintainer của repo được quét lại (auth/rbac.py). Quét chạy
    đồng bộ và tốn tài nguyên, nên người không phải owner/admin không quét được khi repo
    đang quét (409) hoặc vừa quét thành công trong `RESCAN_COOLDOWN` (429)."""
    ctx = principal.context
    access = session.get(RepoAccess, (scope.tenant_id, scope.repo_id, ctx.user_id))
    if not can_rescan(ctx, access.role if access else None):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "cần vai trò developer, hoặc quyền maintainer trên repo này")
    if not is_admin(ctx):
        _check_rescan_rate(scope.repo)
    scan_repo(session, scope, _scan_limits(plan))
    record(session, "repo.rescanned", tenant_id=scope.tenant_id, actor_id=ctx.user_id,
           details={"repo_id": str(scope.repo_id), "name": scope.repo.name,
                    "commit": scope.repo.commit_sha}, ip=client_ip(request))
    session.commit()
    return RepoOut.model_validate(scope.repo)


# Khoảng chờ giữa hai lần quét lại do người không phải owner/admin yêu cầu.
RESCAN_COOLDOWN = timedelta(minutes=10)


def _check_rescan_rate(repo: Repo) -> None:
    if repo.status == SCANNING:
        raise HTTPException(status.HTTP_409_CONFLICT, "repo đang được quét, thử lại sau")
    if repo.scanned_at is not None:
        wait = repo.scanned_at + RESCAN_COOLDOWN - datetime.now(UTC)
        if wait > timedelta(0):
            minutes = max(1, int(wait.total_seconds() // 60) + 1)
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"repo vừa được quét, thử lại sau khoảng {minutes} phút")


@router.get("/{repo_id}/tree")
def tree(scope: ScopeDep, parent: str = Query(default=ROOT_ID, min_length=1)) -> list[NodeOut]:
    """Con trực tiếp của `parent` (mặc định là gốc repo), kèm cờ `has_children`."""
    return [NodeOut.model_validate(n) for n in children(scope, parent)]


@router.get("/{repo_id}/access")
def get_access(scope: ScopeDep, session: SessionDep, _admin: AdminDep) -> list[RepoAccessOut]:
    rows = session.scalars(select(RepoAccess).where(RepoAccess.tenant_id == scope.tenant_id,
                                                    RepoAccess.repo_id == scope.repo_id)
                           .order_by(RepoAccess.created_at))
    return [RepoAccessOut.model_validate(r) for r in rows]


@router.put("/{repo_id}/access/{user_id}")
def grant_access(user_id: uuid.UUID, body: RepoAccessIn, request: Request, scope: ScopeDep,
                 session: SessionDep, admin: AdminDep) -> RepoAccessOut:
    """Cấp quyền tay (`source = 'manual'`); có hiệu lực khi repo ở chế độ `manual`."""
    if session.get(Membership, (scope.tenant_id, user_id)) is None:
        raise NotFoundError("user")
    row = session.get(RepoAccess, (scope.tenant_id, scope.repo_id, user_id))
    if row is None:
        row = RepoAccess(tenant_id=scope.tenant_id, repo_id=scope.repo_id, user_id=user_id,
                         source="manual", granted_by=admin.user.id)
        session.add(row)
    elif row.source != "manual":
        raise HTTPException(status.HTTP_409_CONFLICT, "quyền này do đồng bộ GitHub quản lý")
    old_role = None if row in session.new else row.role
    row.role = body.role
    if old_role != body.role:
        record(session, "repo.access_granted", tenant_id=scope.tenant_id,
               actor_id=admin.user.id, target_id=user_id,
               details={"repo_id": str(scope.repo_id), "name": scope.repo.name,
                        "role": body.role, "from": old_role}, ip=client_ip(request))
    session.commit()
    return RepoAccessOut.model_validate(row)


@router.delete("/{repo_id}/access/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access(user_id: uuid.UUID, request: Request, scope: ScopeDep, session: SessionDep,
                  admin: AdminDep) -> Response:
    row = session.get(RepoAccess, (scope.tenant_id, scope.repo_id, user_id))
    if row is None or row.source != "manual":
        raise NotFoundError("access")
    record(session, "repo.access_revoked", tenant_id=scope.tenant_id, actor_id=admin.user.id,
           target_id=user_id,
           details={"repo_id": str(scope.repo_id), "name": scope.repo.name, "role": row.role},
           ip=client_ip(request))
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
