"""Dấu vân tay (hash) thân của file, class, hàm và method, để biết node nào đã sửa giữa hai
lần quét (worker/scan_changes.py).

Hash lấy trên các dòng [line, end_line] của node, sau khi bỏ khoảng trắng đầu và cuối mỗi
dòng và bỏ dòng trống: thụt lề lại hay thêm dòng trống không tính là sửa. Sửa comment hay
docstring vẫn tính là sửa (chưa tách comment theo từng ngôn ngữ).

Chỉ lưu 16 ký tự hex đầu của SHA-256, không lưu nội dung code (đúng quy tắc của DB). Hash
của class bao gồm thân các method của nó, nên sửa một method thì class chứa nó cũng đổi hash.

Làm chung cho mọi ngôn ngữ vì chỉ cần số dòng, không cần cây cú pháp.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

from .discover.code_reader import source_lines
from .graph import FILE, Graph
from .kinds import CLASS, FUNCTION, METHOD

FINGERPRINT_KINDS = frozenset({FILE, CLASS, FUNCTION, METHOD})
HASH_CHARS = 16


def body_hash(lines: list[str], start: int, end: int) -> str:
    """Hash của các dòng [start, end] (đánh số từ 1, gồm cả hai đầu)."""
    digest = hashlib.sha256()
    for raw in lines[max(start, 1) - 1:max(end, start)]:
        stripped = raw.strip()
        if stripped:
            digest.update(stripped.encode("utf-8", errors="replace"))
            digest.update(b"\n")
    return digest.hexdigest()[:HASH_CHARS]


def fingerprint(graph: Graph, sources: Mapping[str, bytes]) -> None:
    """Gán `body_hash` cho node của các file có trong `sources` (đường dẫn tương đối -> nội
    dung). Node không có số dòng hoặc không thuộc file nào trong `sources` giữ None."""
    split: dict[str, list[str]] = {}
    for node in graph.nodes:
        if node.kind not in FINGERPRINT_KINDS or node.line is None or node.end_line is None:
            continue
        data = sources.get(node.path)
        if data is None:
            continue
        lines = split.get(node.path)
        if lines is None:
            lines = split[node.path] = source_lines(data)
        node.body_hash = body_hash(lines, node.line, node.end_line)
