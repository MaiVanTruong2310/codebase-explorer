"""Điều phối một lần quét: phân tích thư mục rồi ghi đồ thị, cập nhật trạng thái repo.

Core quét đồng bộ trên thư mục cục bộ. Hàng đợi, tải tarball từ GitHub và cập nhật gia
tăng làm sau.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..analysis import PIPELINE_VERSION, Graph, analyze
from ..analysis.discover import RepoTooLargeError, ScanLimits
from ..analysis.discover.git_head import read_head_commit
from ..analysis.graph_buffer import write_graph
from ..tenancy import RepoScope

READY = "ready"
FAILED = "failed"
SCANNING = "scanning"


def scan_repo(session: Session, scope: RepoScope, limits: ScanLimits | None = None) -> Graph:
    """Quét `scope.repo` và commit. Lỗi phân tích được ghi vào repo rồi ném lại.

    `limits`: giới hạn theo gói của workspace (API truyền vào); None là giới hạn mặc định.
    """
    repo = scope.repo
    repo.status, repo.error = SCANNING, None
    session.commit()
    try:
        root = Path(repo.source_path)
        # Đọc commit trước khi phân tích: nếu người dùng đổi nhánh giữa chừng, commit ghi
        # lại là commit lúc bắt đầu quét.
        commit = read_head_commit(root)
        graph = analyze(root, repo.name, limits)
        write_graph(scope, graph)
    except (NotADirectoryError, RepoTooLargeError) as exc:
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
    session.commit()
    return graph
