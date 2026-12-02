"""Điều phối một lần quét: phân tích thư mục rồi ghi đồ thị, cập nhật trạng thái repo.

Quét đồng bộ. Nguồn là thư mục cục bộ (`source_path`) hoặc repo GitHub (`source_url`): khi
đó tải tarball của commit hiện tại của `source_ref` vào thư mục tạm, quét, rồi xoá. Repo gắn
installation GitHub App (`github_installation_id`) tải bằng token của installation, nên đọc
được repo private. Hàng đợi và cập nhật gia tăng làm sau.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..analysis import PIPELINE_VERSION, Graph, analyze
from ..analysis.discover import RepoTooLargeError, ScanLimits
from ..analysis.discover.git_head import read_head_commit
from ..analysis.graph_buffer import write_graph
from ..core.config import get_settings
from ..github import app_auth
from ..github.tarball import GitHubSourceError, fetch_snapshot
from ..store.models import Repo
from ..tenancy import RepoScope
from .scan_changes import record_changes, snapshot

READY = "ready"
FAILED = "failed"
SCANNING = "scanning"


def _analyze_source(session: Session, repo: Repo,
                    limits: ScanLimits | None) -> tuple[Graph, str | None]:
    """(đồ thị, commit đã quét) của nguồn của `repo`."""
    if repo.source_url:
        with fetch_snapshot(repo.source_url, repo.source_ref,
                            get_settings().github_max_tarball_bytes,
                            token=app_auth.token_for_repo(session, repo)) as snapshot:
            return analyze(snapshot.root, repo.name, limits), snapshot.commit_sha
    if not repo.source_path:
        raise NotADirectoryError("repo chưa có nguồn")
    root = Path(repo.source_path)
    # Đọc commit trước khi phân tích: nếu người dùng đổi nhánh giữa chừng, commit ghi
    # lại là commit lúc bắt đầu quét.
    commit = read_head_commit(root)
    return analyze(root, repo.name, limits), commit


def scan_repo(session: Session, scope: RepoScope, limits: ScanLimits | None = None) -> Graph:
    """Quét `scope.repo` và commit. Lỗi phân tích được ghi vào repo rồi ném lại.

    `limits`: giới hạn theo gói của workspace (API truyền vào); None là giới hạn mặc định.
    """
    repo = scope.repo
    repo.status, repo.error = SCANNING, None
    session.commit()
    try:
        graph, commit = _analyze_source(session, repo, limits)
        # Chụp đồ thị cũ trước khi ghi đè để biết node nào thêm, sửa, xoá (scan_changes.py).
        previous = snapshot(scope)
        write_graph(scope, graph)
        summary = record_changes(scope, previous, graph, commit)
    except (NotADirectoryError, RepoTooLargeError, GitHubSourceError) as exc:
        session.rollback()
        repo.status, repo.error = FAILED, str(exc)
        session.commit()
        raise
    except Exception:
        session.rollback()
        # Không ghi chi tiết lỗi lạ vào DB: có thể chứa đường dẫn hay dữ liệu nhạy cảm.
        repo.status, repo.error = FAILED, "lỗi nội bộ khi quét"
        session.commit()
        raise
    repo.status, repo.stats, repo.scanned_at = READY, graph.stats, datetime.now(UTC)
    repo.commit_sha, repo.pipeline_version = commit, PIPELINE_VERSION
    repo.changes_summary = summary
    session.commit()
    return graph
