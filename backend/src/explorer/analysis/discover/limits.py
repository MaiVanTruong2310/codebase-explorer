"""Giới hạn cho một lần quét."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MAX_FILE_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_FILES = 20_000  # Django có khoảng 2.900 file .py
# File cấu hình (tsconfig.json...) không tính vào số file mã nguồn nên có trần riêng.
DEFAULT_MAX_CONFIGS = 2_000
# Tổng dung lượng file sẽ được đọc vào RAM cùng lúc (pipeline giữ nội dung mọi file đến hết
# lần quét). Không có trần này thì 20.000 file x 5 MB vẫn qua được hai giới hạn trên.
DEFAULT_MAX_TOTAL_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ScanLimits:
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES  # file .py lớn hơn bị bỏ qua
    max_files: int = DEFAULT_MAX_FILES  # vượt quá thì dừng quét
    max_configs: int = DEFAULT_MAX_CONFIGS  # số file cấu hình; vượt quá thì dừng quét
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES  # tổng file mã nguồn + cấu hình


class RepoTooLargeError(Exception):
    """Repo vượt giới hạn quét: quá nhiều file, file cấu hình, hoặc quá nhiều dung lượng."""
