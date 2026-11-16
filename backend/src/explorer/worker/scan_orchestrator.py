"""Điều phối một lần quét: phân tích thư mục rồi ghi đồ thị, cập nhật trạng thái repo.

Core quét đồng bộ trên thư mục cục bộ. Hàng đợi, tải tarball từ GitHub và cập nhật gia
tăng làm sau.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..analysis import Graph, analyze
from ..analysis.discover import RepoTooLargeError
from ..analysis.graph_buffer import write_graph
from ..tenancy import RepoScope

READY = "ready"
FAILED = "failed"
SCANNING = "scanning"


def scan_repo(session: Session, scope: RepoScope) -> Graph:
    """Quét `scope.repo` và commit. Lỗi phân tích được ghi vào repo rồi ném lại."""
    repo = scope.repo
    repo.status, repo.error = SCANNING, None
    session.commit()
    try:
        graph = analyze(Path(repo.source_path), repo.name)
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
    session.commit()
    return graph
