"""Điều phối một lần quét: phân tích thư mục rồi ghi đồ thị, cập nhật trạng thái repo.

Quét đồng bộ. Nguồn là thư mục cục bộ (`source_path`) hoặc repo GitHub (`source_url`): khi
đó tải tarball của commit hiện tại của `source_ref` vào thư mục tạm, quét, rồi xoá. Repo gắn
installation GitHub App (`github_installation_id`) tải bằng token của installation, nên đọc
được repo private. Hàng đợi và cập nhật gia tăng làm sau.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ..analysis import PIPELINE_VERSION, Graph, analyze
from ..analysis.discover import RepoTooLargeError, ScanLimits
from ..analysis.discover.git_head import read_head_commit
from ..analysis.graph_buffer import refresh_statistics, write_graph
from ..core.config import get_settings
from ..github import app_auth
from ..github.tarball import GitHubSourceError, fetch_snapshot
from ..store.models import Repo
from ..tenancy import RepoScope
from .scan_changes import record_changes, snapshot

READY = "ready"
FAILED = "failed"
SCANNING = "scanning"
# Lượt quét chiếm repo lâu hơn mức này mà chưa xong thì coi là đã chết (tiến trình sập).
STALE_AFTER = timedelta(minutes=30)


@dataclass(frozen=True, slots=True)
class _Source:
    """Những gì cần để phân tích nguồn, đọc sẵn từ DB để không giữ giao dịch lúc phân tích."""

    name: str
    url: str | None
    ref: str | None
    path: str | None


def _analyze_source(source: _Source, token: str | None,
                    limits: ScanLimits | None) -> tuple[Graph, str | None]:
    """(đồ thị, commit đã quét) của nguồn. Không đụng tới DB."""
    if source.url:
        with fetch_snapshot(source.url, source.ref, get_settings().github_max_tarball_bytes,
                            token=token) as snap:
            return analyze(snap.root, source.name, limits), snap.commit_sha
    if not source.path:
        raise NotADirectoryError("repo chưa có nguồn")
    root = Path(source.path)
    # Đọc commit trước khi phân tích: nếu người dùng đổi nhánh giữa chừng, commit ghi
    # lại là commit lúc bắt đầu quét.
    commit = read_head_commit(root)
    return analyze(root, source.name, limits), commit


class ScanInProgressError(Exception):
    """Repo đang được một lượt quét khác xử lý (API trả 409)."""


def is_scanning(repo: Repo, at: datetime | None = None) -> bool:
    """Repo đang có lượt quét còn hiệu lực. Lượt chiếm quá `STALE_AFTER` (hoặc không có dấu
    thời gian) là tiến trình đã chết: không tính, để repo treo ở `scanning` quét lại được."""
    if repo.status != SCANNING or repo.scanning_started_at is None:
        return False
    return (at or datetime.now(UTC)) - repo.scanning_started_at <= STALE_AFTER


def _claim(session: Session, repo: Repo) -> datetime:
    """Chiếm repo để quét bằng một câu UPDATE có điều kiện: hai request đồng thời không thể
    cùng thắng (đọc rồi ghi status ở tầng ORM thì cả hai cùng thấy chưa quét). Lượt quét chiếm
    quá `STALE_AFTER` được coi là đã chết nên cho chiếm lại. Trả về dấu thời gian chiếm, dùng
    làm "lease": lúc ghi kết quả phải còn đúng dấu này (`_hold_lease`)."""
    now = datetime.now(UTC)
    result = session.execute(
        update(Repo)
        .where(Repo.tenant_id == repo.tenant_id, Repo.id == repo.id,
               or_(Repo.status.is_distinct_from(SCANNING), Repo.scanning_started_at.is_(None),
                   Repo.scanning_started_at < now - STALE_AFTER))
        .values(status=SCANNING, error=None, scanning_started_at=now)
        .execution_options(synchronize_session=False))
    if result.rowcount == 0:  # type: ignore[attr-defined]
        session.rollback()
        raise ScanInProgressError("repo đang được quét, thử lại sau")
    session.commit()
    return now


def _hold_lease(session: Session, repo: Repo, claimed_at: datetime) -> bool:
    """Khoá dòng repo (FOR UPDATE, giữ tới hết giao dịch) và cho biết lượt quét này còn giữ
    repo không. Lượt chạy quá `STALE_AFTER` có thể đã bị lượt khác chiếm lại: khi đó không
    được ghi đồ thị hay trạng thái nữa, kẻo ghi đè kết quả của lượt mới."""
    current = session.execute(
        select(Repo.status, Repo.scanning_started_at)
        .where(Repo.tenant_id == repo.tenant_id, Repo.id == repo.id)
        .with_for_update()).one_or_none()
    return current is not None and current.status == SCANNING \
        and current.scanning_started_at == claimed_at


def _fail(session: Session, repo: Repo, claimed_at: datetime, error: str) -> None:
    """Ghi lỗi vào repo nếu lượt quét này còn giữ repo; mất lease thì để nguyên."""
    session.rollback()
    if _hold_lease(session, repo, claimed_at):
        session.execute(
            update(Repo).where(Repo.tenant_id == repo.tenant_id, Repo.id == repo.id)
            .values(status=FAILED, error=error, scanning_started_at=None)
            .execution_options(synchronize_session=False))
    session.commit()
    session.refresh(repo)
    session.commit()  # refresh mở giao dịch đọc: đóng lại ngay


def scan_repo(session: Session, scope: RepoScope, limits: ScanLimits | None = None) -> Graph:
    """Quét `scope.repo` và commit. Lỗi phân tích được ghi vào repo rồi ném lại. Repo đang
    được quét thì ném `ScanInProgressError` mà không đụng vào trạng thái của lượt đang chạy.

    Trong lúc tải tarball và phân tích (có thể nhiều phút) không giữ giao dịch nào: kết nối
    "idle in transaction" lâu làm cạn pool, chặn VACUUM và bị
    `idle_in_transaction_session_timeout` cắt. Kết quả chỉ được ghi khi lượt này còn giữ
    lease (`_hold_lease`); mất lease thì ném `ScanInProgressError` và không ghi gì.

    `limits`: giới hạn theo gói của workspace (API truyền vào); None là giới hạn mặc định.
    """
    repo = scope.repo
    claimed_at = _claim(session, repo)
    try:
        session.refresh(repo)
        source = _Source(repo.name, repo.source_url, repo.source_ref, repo.source_path)
        if source.url:
            app_auth.ensure_repo_access(session, repo)
        session.commit()  # đóng giao dịch đọc trước khi tải và phân tích
        token = app_auth.installation_token_for(repo) if source.url else None
        graph, commit = _analyze_source(source, token, limits)
        if not _hold_lease(session, repo, claimed_at):
            session.rollback()
            raise _LeaseLost
        # Chụp đồ thị cũ trước khi ghi đè để biết node nào thêm, sửa, xoá (scan_changes.py).
        previous = snapshot(scope)
        write_graph(scope, graph)
        summary = record_changes(scope, previous, graph, commit)
    except _LeaseLost:
        session.refresh(repo)
        session.commit()
        raise ScanInProgressError(
            "lượt quét chạy quá lâu và repo đã được một lượt quét khác nhận") from None
    except (NotADirectoryError, RepoTooLargeError, GitHubSourceError) as exc:
        _fail(session, repo, claimed_at, str(exc))
        raise
    except Exception:
        # Không ghi chi tiết lỗi lạ vào DB: có thể chứa đường dẫn hay dữ liệu nhạy cảm.
        _fail(session, repo, claimed_at, "lỗi nội bộ khi quét")
        raise
    repo.status, repo.stats, repo.scanned_at = READY, graph.stats, datetime.now(UTC)
    repo.commit_sha, repo.pipeline_version = commit, PIPELINE_VERSION
    repo.changes_summary, repo.scanning_started_at = summary, None
    repo.error = None
    session.commit()
    refresh_statistics(session)  # sau commit: không giữ khoá bảng suốt lần quét
    return graph


class _LeaseLost(Exception):
    """Nội bộ: lượt quét đã mất repo vào tay lượt khác."""
