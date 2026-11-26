"""Trích xuất type, method, lời gọi và import từ file Java bằng tree-sitter."""

from __future__ import annotations

import tree_sitter as ts
import tree_sitter_java

from .extractor import erase, extract, short_type
from .model import JavaCall, JavaFile, JavaMethod, JavaRef, JavaType

_LANGUAGE = ts.Language(tree_sitter_java.language())


def new_parser() -> ts.Parser:
    return ts.Parser(_LANGUAGE)


def extract_source(source: str, rel_path: str = "Main.java") -> JavaFile:
    """Tiện cho test: parse một chuỗi mã nguồn Java."""
    data = source.encode("utf-8")
    return extract(new_parser().parse(data), rel_path, data)


__all__ = ["JavaCall", "JavaFile", "JavaMethod", "JavaRef", "JavaType", "erase", "extract",
           "extract_source", "new_parser", "short_type"]
