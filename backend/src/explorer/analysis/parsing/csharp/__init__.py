"""Trích xuất type, method, lời gọi và `using` từ file C# bằng tree-sitter.

`#if`: grammar đọc được cả các nhánh `#if`/`#elif`/`#else` khi chỉ thị nằm giữa câu lệnh hoặc
thành viên. Khi chỉ thị nằm giữa một biểu thức (giữa các đối số) thì cây có lỗi; lúc đó parse lại
bản đã bỏ nhánh `#elif`/`#else` (giữ số dòng) và dùng bản nào ít lỗi hơn. Kết quả đo ở giai
đoạn 0, xem `docs/design/csharp-plan.md`.
"""

from __future__ import annotations

import re

import tree_sitter as ts
import tree_sitter_c_sharp

from .extractor import erase, extract, normalize, short_type
from .model import CsFile

_LANGUAGE = ts.Language(tree_sitter_c_sharp.language())
_DIRECTIVE = re.compile(rb"^\s*#\s*(if|elif|else|endif)\b")


def new_parser() -> ts.Parser:
    return ts.Parser(_LANGUAGE)


def first_branch(data: bytes) -> bytes:
    """Giữ nhánh `#if` đầu, thay các dòng của nhánh `#elif`/`#else` và dòng chỉ thị bằng dòng
    trống để số dòng không đổi."""
    out: list[bytes] = []
    skipping: list[bool] = []
    for line in data.split(b"\n"):
        m = _DIRECTIVE.match(line)
        if m:
            word = m.group(1)
            if word == b"if":
                skipping.append(False)
            elif word in (b"elif", b"else") and skipping:
                skipping[-1] = True
            elif word == b"endif" and skipping:
                skipping.pop()
            out.append(b"")
            continue
        out.append(b"" if any(skipping) else line)
    return b"\n".join(out)


def _errors(tree: ts.Tree) -> int:
    count = 0
    stack = [tree.root_node]
    while stack:
        n = stack.pop()
        if n.type == "ERROR" or n.is_missing:
            count += 1
            continue
        if n.has_error:
            stack.extend(n.children)
    return count


def parse_file(parser: ts.Parser, rel_path: str, data: bytes) -> CsFile:
    tree = parser.parse(data)
    if tree.root_node.has_error and re.search(rb"(?m)^\s*#\s*if\b", data):
        alt = parser.parse(first_branch(data))
        if _errors(alt) < _errors(tree):
            out = extract(alt, rel_path, data)
            out.preprocessed = True
            return out
    return extract(tree, rel_path, data)


def extract_source(source: str, rel_path: str = "Program.cs") -> CsFile:
    """Tiện cho test: parse một chuỗi mã nguồn C#."""
    return parse_file(new_parser(), rel_path, source.encode("utf-8"))


__all__ = ["CsFile", "erase", "extract", "extract_source", "first_branch", "new_parser",
           "normalize", "parse_file", "short_type"]
