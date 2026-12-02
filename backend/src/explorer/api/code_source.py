"""Đọc đoạn code của một node từ nguồn của repo (không lưu code trong DB).

- Repo cục bộ: đọc thư mục `source_path` (`code_reader.read_lines`).
- Repo GitHub: đọc file tại `commit_sha` của đồ thị hiện có, nên số dòng khớp với lần quét
  ngay cả khi nhánh đã có commit mới. Repo đọc qua GitHub App dùng token của installation.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from ..analysis.discover.code_reader import CodeSlice, read_lines, slice_lines
from ..core.errors import NotFoundError
from ..github import app_auth
from ..github.contents import fetch_file
from ..store.models import Repo


def read_code(db: Session, repo: Repo, rel_path: str, start: int, end: int | None) -> CodeSlice:
    if repo.source_url:
        if not repo.commit_sha:
            raise NotFoundError("file")  # chưa quét xong lần nào
        data = fetch_file(repo.source_url, repo.commit_sha, rel_path,
                          token=app_auth.token_for_repo(db, repo))
        return slice_lines(data, rel_path, start, end)
    if not repo.source_path:
        raise NotFoundError("file")
    return read_lines(Path(repo.source_path), rel_path, start, end)
