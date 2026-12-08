"""Đọc một đoạn code từ thư mục repo theo file và dòng.

Code không lưu trong cơ sở dữ liệu, chỉ đọc từ nguồn khi người dùng mở. Chỉ đọc file nằm
trong gốc repo, không đi theo symlink, và giới hạn số dòng trả về.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ...core.errors import NotFoundError
from .limits import DEFAULT_MAX_FILE_BYTES

MAX_LINES = 2000


@dataclass(frozen=True, slots=True)
class CodeSlice:
    path: str
    start_line: int
    end_line: int  # dòng cuối thực sự trả về
    text: str
    truncated: bool  # True nếu bị cắt bớt vì vượt MAX_LINES


def safe_rel_path(rel_path: str) -> PurePosixPath:
    """Đường dẫn tương đối trong repo; từ chối đường dẫn tuyệt đối, chứa `..`, ký tự NUL
    (hàm hệ thống tệp ném ValueError, thành 500) hoặc dấu gạch ngược (trên Windows là dấu
    phân cách, nên `a\\..` lọt qua kiểm `..` của PurePosixPath)."""
    if "\x00" in rel_path or "\\" in rel_path:
        raise NotFoundError("file")
    rel = PurePosixPath(rel_path)
    if not rel.parts or rel.is_absolute() or ".." in rel.parts:
        raise NotFoundError("file")
    return rel


def source_lines(data: bytes) -> list[str]:
    """Các dòng của file, tách như tree-sitter đếm dòng: chỉ theo `\\n` (bỏ `\\r` cuối dòng).
    `str.splitlines()` còn tách ở `\\f`, `\\v`, `\\u2028`... nên lệch số dòng của node."""
    text = data.decode("utf-8", errors="replace")
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def slice_lines(data: bytes, rel_path: str, start: int = 1, end: int | None = None,
                max_lines: int = MAX_LINES) -> CodeSlice:
    """Cắt dòng `start`..`end` (tính từ 1, gồm cả hai đầu) từ nội dung file `data`."""
    lines = source_lines(data)
    start = max(start, 1)
    last = len(lines) if end is None else min(end, len(lines))
    truncated = last - start + 1 > max_lines
    if truncated:
        last = start + max_lines - 1
    return CodeSlice(rel_path, start, last, "\n".join(lines[start - 1:last]), truncated)


def read_lines(root: Path, rel_path: str, start: int = 1, end: int | None = None,
               max_lines: int = MAX_LINES) -> CodeSlice:
    """Đọc dòng `start`..`end` (tính từ 1, gồm cả hai đầu) của `rel_path` trong `root`."""
    rel = safe_rel_path(rel_path)
    root = root.resolve()
    path = root.joinpath(*rel.parts)
    # Kiểm tra từng thành phần: không có symlink nào trên đường đi.
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise NotFoundError("file")
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise NotFoundError("file")
    if path.stat().st_size > DEFAULT_MAX_FILE_BYTES:
        raise NotFoundError("file")

    return slice_lines(path.read_bytes(), rel_path, start, end, max_lines)
