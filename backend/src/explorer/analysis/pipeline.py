"""Quét toàn bộ một thư mục repo: discover -> (mỗi ngôn ngữ: parsing -> resolve) -> đồ thị."""

from __future__ import annotations

from pathlib import Path

from .discover import ScanLimits, list_source_files
from .fingerprint import fingerprint
from .graph import Graph, GraphBuilder
from .languages import LANGUAGES, Language, SourceText, config_language, language_for


def analyze(root: Path, name: str | None = None, limits: ScanLimits | None = None,
            languages: tuple[Language, ...] = LANGUAGES) -> Graph:
    """Phân tích repo ở `root`. Kết quả chỉ chứa tên, số dòng, đường dẫn tương đối."""
    root = root.resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"không phải thư mục: {root.name}")
    extensions = sorted({ext for lang in languages for ext in lang.extensions})

    def owner(rel_path: str) -> Language | None:
        """Ngôn ngữ của file, None nếu file nằm trong thư mục ngôn ngữ đó bỏ qua (`target/`
        với Java, `.next/` với TS)."""
        lang = language_for(rel_path, languages) or config_language(
            rel_path.rsplit("/", 1)[-1], languages)
        if lang is None or lang.skip_dirs.intersection(rel_path.split("/")[:-1]):
            return None
        return lang

    # Lọc ngay khi duyệt: file build không bị tính vào giới hạn số file và dung lượng.
    listing = list_source_files(
        root, extensions, limits,
        is_config=lambda fname: config_language(fname, languages) is not None,
        accept=lambda rel: owner(rel) is not None)
    by_language: dict[str, list[SourceText]] = {lang.name: [] for lang in languages}
    unreadable: list[str] = []
    for sf in [*listing.files, *listing.configs]:
        lang = owner(sf.rel_path)
        if lang is None:
            continue
        try:
            data = sf.path.read_bytes()
        except OSError:
            unreadable.append(sf.rel_path)
            continue
        by_language[lang.name].append(SourceText(sf.rel_path, data))

    builder = GraphBuilder(name or root.name)
    for lang in languages:
        if by_language[lang.name]:
            lang.contribute(by_language[lang.name], builder)
    graph = builder.build()
    fingerprint(graph, {s.rel_path: s.data for texts in by_language.values() for s in texts})
    graph.stats["skipped_large_files"] = listing.skipped_large
    graph.stats["skipped_symlinks"] = listing.skipped_symlinks
    graph.stats["unreadable_files"] = unreadable
    return graph
