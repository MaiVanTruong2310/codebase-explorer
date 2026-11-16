"""Quét toàn bộ một thư mục repo: discover -> parsing -> resolve -> đồ thị."""

from __future__ import annotations

from pathlib import Path

from .discover import ScanLimits, list_python_files
from .graph import Graph, build_graph
from .parsing.python import FileResult, extract, new_parser
from .resolve import resolve_all


def analyze(root: Path, name: str | None = None, limits: ScanLimits | None = None) -> Graph:
    """Phân tích repo ở `root`. Kết quả chỉ chứa tên, số dòng, đường dẫn tương đối."""
    root = root.resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"không phải thư mục: {root.name}")
    listing = list_python_files(root, limits)
    parser = new_parser()
    files: list[FileResult] = []
    unreadable: list[str] = []
    for pf in listing.files:
        try:
            data = pf.path.read_bytes()
        except OSError:
            unreadable.append(pf.rel_path)
            continue
        # tree-sitter làm việc trên byte nên file không phải UTF-8 vẫn parse được.
        files.append(extract(parser.parse(data), pf.rel_path, data))

    index, resolutions = resolve_all(files)
    graph = build_graph(name or root.name, files, index, resolutions)
    graph.stats["skipped_large_files"] = listing.skipped_large
    graph.stats["skipped_symlinks"] = listing.skipped_symlinks
    graph.stats["unreadable_files"] = unreadable
    return graph
