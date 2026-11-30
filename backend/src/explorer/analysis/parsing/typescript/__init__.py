"""Trích xuất định nghĩa, lời gọi, import và export từ file TypeScript/JavaScript.

Grammar theo đuôi file (plan TS/JS, quyết định T2): `typescript` cho `.ts .mts .cts`, `tsx`
cho `.tsx`, `tree-sitter-javascript` cho `.js .jsx .mjs .cjs` (grammar JS có JSX). Không parse
`.tsx` bằng grammar `typescript`, vì grammar đó làm rơi lời gọi trong JSX (ý tưởng từ Graphify,
xem `docs/reference-graphify.md`).
"""

from __future__ import annotations

import tree_sitter as ts
import tree_sitter_javascript
import tree_sitter_typescript

from .extractor import extract, preprocess
from .model import TsCall, TsDef, TsExport, TsFile, TsImport

TYPESCRIPT = "typescript"
JAVASCRIPT = "javascript"

TS_EXTENSIONS = (".ts", ".mts", ".cts")
TSX_EXTENSIONS = (".tsx",)
JS_EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs")
EXTENSIONS = (*TS_EXTENSIONS, *TSX_EXTENSIONS, *JS_EXTENSIONS)

_TS = ts.Language(tree_sitter_typescript.language_typescript())
_TSX = ts.Language(tree_sitter_typescript.language_tsx())
_JS = ts.Language(tree_sitter_javascript.language())


class Parsers:
    """Một parser cho mỗi grammar, dùng lại cho mọi file trong một lần quét."""

    def __init__(self) -> None:
        self._ts = ts.Parser(_TS)
        self._tsx = ts.Parser(_TSX)
        self._js = ts.Parser(_JS)

    def for_path(self, rel_path: str) -> tuple[ts.Parser, str]:
        """Parser và tên ngôn ngữ ghi cho file (`typescript` hoặc `javascript`)."""
        if rel_path.endswith(TSX_EXTENSIONS):
            return self._tsx, TYPESCRIPT
        if rel_path.endswith(JS_EXTENSIONS):
            return self._js, JAVASCRIPT
        return self._ts, TYPESCRIPT


def parse_file(parsers: Parsers, rel_path: str, data: bytes,
               is_test_file: bool = False) -> TsFile:
    parser, language = parsers.for_path(rel_path)
    data = preprocess(data)
    return extract(parser.parse(data), rel_path, language, data, is_test_file)


def extract_source(source: str, rel_path: str = "main.ts", is_test_file: bool = False) -> TsFile:
    """Tiện cho test: parse một chuỗi mã nguồn."""
    return parse_file(Parsers(), rel_path, source.encode("utf-8"), is_test_file)


__all__ = ["EXTENSIONS", "JAVASCRIPT", "TYPESCRIPT", "Parsers", "TsCall", "TsDef", "TsExport",
           "TsFile", "TsImport", "extract", "extract_source", "parse_file"]
