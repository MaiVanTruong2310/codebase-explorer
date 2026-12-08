"""Trích xuất package, import, type, hàm, method và lời gọi từ file Go bằng tree-sitter.

Grammar `tree-sitter-go` (MIT). Phiên bản chạy được và các cú pháp đã thử ghi ở
`docs/design/go-plan.md`, mục "Kết quả giai đoạn 0".
"""

from __future__ import annotations

import tree_sitter as ts
import tree_sitter_go

from .extractor import extract, parse_type
from .model import GoFile

GO = "go"
EXTENSIONS = (".go",)
_LANGUAGE = ts.Language(tree_sitter_go.language())


def new_parser() -> ts.Parser:
    return ts.Parser(_LANGUAGE)


def is_go_test_file(rel_path: str) -> bool:
    """File test theo quy ước của `go test`: tên kết thúc bằng `_test.go`."""
    return rel_path.endswith("_test.go")


def parse_file(parser: ts.Parser, rel_path: str, data: bytes) -> GoFile:
    tree = parser.parse(data)
    return extract(rel_path, tree.root_node, data, is_go_test_file(rel_path))


__all__ = ["EXTENSIONS", "GO", "GoFile", "is_go_test_file", "new_parser", "parse_file",
           "parse_type"]
