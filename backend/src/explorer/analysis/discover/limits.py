"""Giới hạn cho một lần quét."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MAX_FILE_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_FILES = 20_000  # Django có khoảng 2.900 file .py


@dataclass(frozen=True, slots=True)
class ScanLimits:
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES  # file .py lớn hơn bị bỏ qua
    max_files: int = DEFAULT_MAX_FILES  # vượt quá thì dừng quét


class RepoTooLargeError(Exception):
    """Repo có nhiều file .py hơn `ScanLimits.max_files`."""
