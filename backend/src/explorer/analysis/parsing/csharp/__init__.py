"""Trích xuất type, method, lời gọi và `using` từ file C# bằng tree-sitter.

`#if`: grammar đọc được cả các nhánh `#if`/`#elif`/`#else` khi chỉ thị nằm giữa câu lệnh hoặc
thành viên. Khi chỉ thị nằm giữa một biểu thức (giữa các đối số) thì cây có lỗi; lúc đó parse lại
bản đã bỏ nhánh `#elif`/`#else` (giữ số dòng, các dòng bị bỏ thành khoảng trắng cùng độ dài để
giữ cả vị trí byte) và dùng bản nào ít lỗi hơn. Tên trong cây được cắt từ chính bản đã parse.
Kết quả đo ở giai đoạn 0, xem `docs/design/csharp-plan.md`.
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


def _blank(line: bytes) -> bytes:
    """Dòng toàn khoảng trắng cùng độ dài (giữ `\r`), để vị trí byte phía sau không đổi."""
    return b" " * len(line.rstrip(b"\r")) + (b"\r" if line.endswith(b"\r") else b"")


def _code_lines(data: bytes) -> list[bool]:
    """Mỗi dòng: True nếu dòng bắt đầu ở ngoài chuỗi verbatim `@"..."`, raw string
    `\"\"\"...\"\"\"` và chú thích khối, tức là `#if` ở đầu dòng đó là chỉ thị thật."""
    out: list[bool] = []
    state = ""  # "", "block", "verbatim", "raw:<số dấu nháy>"
    for line in data.split(b"\n"):
        out.append(state == "")
        i = 0
        n = len(line)
        while i < n:
            if state == "block":
                end = line.find(b"*/", i)
                if end < 0:
                    break
                state, i = "", end + 2
            elif state == "verbatim":
                j = line.find(b'"', i)
                if j < 0:
                    break
                if line[j + 1:j + 2] == b'"':
                    i = j + 2
                else:
                    state, i = "", j + 1
            elif state.startswith("raw:"):
                quotes = b'"' * int(state[4:])
                end = line.find(quotes, i)
                if end < 0:
                    break
                state, i = "", end + len(quotes)
            else:
                ch = line[i:i + 1]
                if line.startswith(b"//", i):
                    break
                if line.startswith(b"/*", i):
                    state, i = "block", i + 2
                elif line.startswith(b'"""', i):
                    k = i
                    while line[k:k + 1] == b'"':
                        k += 1
                    state, i = f"raw:{k - i}", k
                elif ch == b"@" and line[i + 1:i + 2] == b'"' or (
                        # Chuỗi verbatim nội suy viết theo cả hai thứ tự: `$@"..."`, `@$"..."`.
                        ch == b"$" and line[i + 1:i + 3] == b'@"') or (
                        ch == b"@" and line[i + 1:i + 3] == b'$"'):
                    state, i = "verbatim", line.find(b'"', i) + 1
                elif ch == b'"':  # chuỗi thường: tới dấu nháy không bị escape
                    i += 1
                    while i < n and line[i:i + 1] != b'"':
                        i += 2 if line[i:i + 1] == b"\\" else 1
                    i += 1
                elif ch == b"'":
                    i += 1
                    while i < n and line[i:i + 1] != b"'":
                        i += 2 if line[i:i + 1] == b"\\" else 1
                    i += 1
                else:
                    i += 1
    return out


def first_branch(data: bytes) -> bytes:
    """Giữ nhánh `#if` đầu, thay các dòng của nhánh `#elif`/`#else` và dòng chỉ thị bằng
    khoảng trắng cùng độ dài, để cả số dòng lẫn vị trí byte không đổi. Dòng `#...` nằm trong
    chuỗi verbatim/raw hoặc chú thích khối không phải chỉ thị."""
    out: list[bytes] = []
    skipping: list[bool] = []
    lines = data.split(b"\n")
    code = _code_lines(data)
    for line, is_code in zip(lines, code, strict=True):
        m = _DIRECTIVE.match(line) if is_code else None
        if m:
            word = m.group(1)
            if word == b"if":
                skipping.append(False)
            elif word in (b"elif", b"else") and skipping:
                skipping[-1] = True
            elif word == b"endif" and skipping:
                skipping.pop()
            out.append(_blank(line))
            continue
        out.append(_blank(line) if any(skipping) else line)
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
        stripped = first_branch(data)
        alt = parser.parse(stripped)
        if _errors(alt) < _errors(tree):
            # Cắt tên từ chính bản đã parse (cùng độ dài nên vị trí byte khớp cả bản gốc).
            out = extract(alt, rel_path, stripped)
            out.preprocessed = True
            return out
    return extract(tree, rel_path, data)


def extract_source(source: str, rel_path: str = "Program.cs") -> CsFile:
    """Tiện cho test: parse một chuỗi mã nguồn C#."""
    return parse_file(new_parser(), rel_path, source.encode("utf-8"))


__all__ = ["CsFile", "erase", "extract", "extract_source", "first_branch", "new_parser",
           "normalize", "parse_file", "short_type"]
