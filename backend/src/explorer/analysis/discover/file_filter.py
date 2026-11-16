"""Liệt kê file .py cần phân tích trong một thư mục repo."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .limits import RepoTooLargeError, ScanLimits

SKIP_DIRS = frozenset({".git", "venv", ".venv", "node_modules", "__pycache__",
                       "site-packages", "build", "dist"})


@dataclass(slots=True)
class PythonFile:
    path: Path
    rel_path: str  # dạng posix, tương đối với gốc repo


@dataclass(slots=True)
class FileListing:
    files: list[PythonFile] = field(default_factory=list)
    skipped_large: list[str] = field(default_factory=list)
    skipped_symlinks: list[str] = field(default_factory=list)


def list_python_files(root: Path, limits: ScanLimits | None = None) -> FileListing:
    """Duyệt repo theo thứ tự ổn định, bỏ qua thư mục trong SKIP_DIRS.

    Không đi theo symlink (cả thư mục lẫn file) để không đọc ra ngoài repo.
    """
    limits = limits or ScanLimits()
    out = FileListing()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            path = Path(dirpath) / fname
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                out.skipped_symlinks.append(rel)
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size > limits.max_file_bytes:
                out.skipped_large.append(rel)
                continue
            out.files.append(PythonFile(path, rel))
            if len(out.files) > limits.max_files:
                raise RepoTooLargeError(f"repo có hơn {limits.max_files} file .py")
    return out
