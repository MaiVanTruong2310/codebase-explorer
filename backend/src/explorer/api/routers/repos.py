"""Repo: liệt kê, thêm (quét thư mục cục bộ), quét lại, cây thư mục."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, status

from ...analysis.discover import ScanLimits
from ...analysis.graph import ROOT_ID
from ...core.config import get_settings
from ...core.plans import PlanLimits, check_new_repo
from ...store.queries import children
from ...tenancy import create_repo, find_repo_by_name, list_repos, open_repo
from ...worker.scan_orchestrator import scan_repo
from ..deps import ContextDep, PlanDep, ScopeDep, SessionDep
from ..schemas import NodeOut, RepoCreate, RepoOut

router = APIRouter(prefix="/repos", tags=["repos"])


def _scan_limits(plan: PlanLimits) -> ScanLimits:
    """Số file mỗi repo theo gói; các giới hạn khác (kích thước file) giữ mặc định."""
    return ScanLimits(max_files=plan.max_files)


@router.get("")
def get_repos(session: SessionDep, ctx: ContextDep) -> list[RepoOut]:
    return [RepoOut.model_validate(r) for r in list_repos(session, ctx)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_repo(body: RepoCreate, session: SessionDep, ctx: ContextDep, plan: PlanDep) -> RepoOut:
    """Thêm một thư mục trên máy chạy backend và quét ngay (đồng bộ).

    Lần quét đầu lỗi thì xóa repo vừa tạo (chưa có đồ thị nào) rồi trả lỗi, để người dùng
    sửa thư mục và thêm lại cùng tên. Giữ lại thì repo kẹt ở trạng thái `failed`: không mở
    được vì chưa có đồ thị, và thêm lại bị 409.

    Gói của workspace giới hạn số repo (403) và số file mỗi repo (422 khi quét).
    """
    if not get_settings().local_scan_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "quét thư mục cục bộ đang tắt")
    check_new_repo(plan, len(list_repos(session, ctx)))
    path = Path(body.path).expanduser()
    if not path.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "đường dẫn không phải thư mục")
    path = path.resolve()
    name = body.name or path.name
    if find_repo_by_name(session, ctx, name) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "đã có repo cùng tên")
    repo = create_repo(session, ctx, name, str(path))
    session.commit()
    try:
        scan_repo(session, open_repo(session, ctx, repo.id), _scan_limits(plan))
    except Exception:
        # scan_repo đã rollback phần đồ thị và commit trạng thái failed; xóa luôn repo.
        session.delete(repo)
        session.commit()
        raise
    return RepoOut.model_validate(repo)


@router.get("/{repo_id}")
def get_repo(scope: ScopeDep) -> RepoOut:
    return RepoOut.model_validate(scope.repo)


@router.post("/{repo_id}/scan")
def rescan(scope: ScopeDep, session: SessionDep, plan: PlanDep) -> RepoOut:
    """Quét lại theo gói hiện tại: repo vượt số file của gói thì quét lỗi (422) nhưng đồ thị
    của lần quét thành công trước vẫn giữ nguyên để xem."""
    scan_repo(session, scope, _scan_limits(plan))
    return RepoOut.model_validate(scope.repo)


@router.get("/{repo_id}/tree")
def tree(scope: ScopeDep, parent: str = Query(default=ROOT_ID, min_length=1)) -> list[NodeOut]:
    """Con trực tiếp của `parent` (mặc định là gốc repo), kèm cờ `has_children`."""
    return [NodeOut.model_validate(n) for n in children(scope, parent)]
