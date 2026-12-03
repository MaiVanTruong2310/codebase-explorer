"""Liệt kê file mã nguồn cần phân tích trong một thư mục repo."""

from __future__ import annotations

import os
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path

from .limits import RepoTooLargeError, ScanLimits

# Thư mục bỏ qua với mọi ngôn ngữ. Thư mục chỉ bỏ qua với một ngôn ngữ (ví dụ `target/` của
# Maven) khai báo ở `LanguageSpec.skip_dirs`, để không làm mất file của ngôn ngữ khác.
SKIP_DIRS = frozenset({".git", "venv", ".venv", "node_modules", "__pycache__",
                       "site-packages", "build", "dist"})


@dataclass(slots=True)
class SourceFile:
    path: Path
    rel_path: str  # dạng posix, tương đối với gốc repo


# Tên cũ, giữ cho code và test đang dùng.
PythonFile = SourceFile


@dataclass(slots=True)
class FileListing:
    files: list[SourceFile] = field(default_factory=list)
    # File cấu hình mà một ngôn ngữ cần đọc (tsconfig.json); không tính vào giới hạn số file.
    configs: list[SourceFile] = field(default_factory=list)
    skipped_large: list[str] = field(default_factory=list)
    skipped_symlinks: list[str] = field(default_factory=list)


def _describe(extensions: Collection[str]) -> str:
    return "file " + "/".join(sorted(extensions))


def list_source_files(root: Path, extensions: Collection[str],
                      limits: ScanLimits | None = None,
                      is_config: Callable[[str], bool] | None = None,
                      accept: Callable[[str], bool] | None = None) -> FileListing:
    """Duyệt repo theo thứ tự ổn định, lấy file có đuôi trong `extensions` (gồm dấu chấm,
    ví dụ `.py`), bỏ qua thư mục trong SKIP_DIRS. File có tên mà `is_config` nhận được đưa vào
    `configs`. `accept(rel_path)` trả False thì bỏ file trước khi đếm vào giới hạn (ví dụ file
    `.js` trong `.next/`, thư mục chỉ bỏ qua với một ngôn ngữ).

    Không đi theo symlink (cả thư mục lẫn file) để không đọc ra ngoài repo. Giới hạn số file
    tính chung cho mọi ngôn ngữ; file cấu hình có trần riêng, và tổng dung lượng cả hai loại
    bị chặn (`ScanLimits.max_total_bytes`) vì pipeline đọc hết vào RAM.
    """
    limits = limits or ScanLimits()
    wanted = tuple(extensions)
    out = FileListing()
    total_bytes = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            config = is_config is not None and is_config(fname)
            if not config and not fname.endswith(wanted):
                continue
            path = Path(dirpath) / fname
            rel = path.relative_to(root).as_posix()
            if accept is not None and not accept(rel):
                continue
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
            total_bytes += size
            if total_bytes > limits.max_total_bytes:
                raise RepoTooLargeError(
                    f"mã nguồn của repo vượt {limits.max_total_bytes // (1024 * 1024)} MB")
            if config:
                out.configs.append(SourceFile(path, rel))
                if len(out.configs) > limits.max_configs:
                    raise RepoTooLargeError(
                        f"repo có hơn {limits.max_configs} file cấu hình")
                continue
            out.files.append(SourceFile(path, rel))
            if len(out.files) > limits.max_files:
                raise RepoTooLargeError(
                    f"repo có hơn {limits.max_files} {_describe(extensions)}")
    return out


def list_python_files(root: Path, limits: ScanLimits | None = None) -> FileListing:
    """Chỉ lấy file `.py`. Giữ để tương thích với code cũ."""
    return list_source_files(root, (".py",), limits)
