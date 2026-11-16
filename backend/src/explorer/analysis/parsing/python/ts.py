"""Parser tree-sitter cho Python và tiện ích đọc text của node."""

from __future__ import annotations

import tree_sitter_python as tsp
from tree_sitter import Language, Node, Parser

PY_LANGUAGE = Language(tsp.language())


def new_parser() -> Parser:
    return Parser(PY_LANGUAGE)


def node_text(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")
