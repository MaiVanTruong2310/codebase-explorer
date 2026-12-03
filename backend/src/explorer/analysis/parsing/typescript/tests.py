"""Nhận diện cấu trúc bài test JS/TS: `describe`, `it`/`test` và hook `beforeEach`...

Jest, Vitest, Mocha và Playwright đều viết bài test là callback ẩn danh truyền cho `it/test`,
nên không có tên hàm để làm node. Mỗi lời gọi `it/test` trong file test thành một node test
ảo (plan TS/JS, quyết định T5). Không kiểm tra framework là gì, không cần import
`describe/it` (Jest và Vitest có globals).

Ý tưởng nhận `describe/it/test` lấy từ codebase-memory-mcp (`pass_tests.c`, xem
`docs/reference-codebase-memory-mcp.md`); cách đặt tên node ảo, hook và cạnh USES_FIXTURE là
của dự án này.
"""

from __future__ import annotations

from dataclasses import dataclass

import tree_sitter as ts

DESCRIBE = "describe"
TEST = "test"
HOOK = "hook"

_DESCRIBE_NAMES = frozenset({"describe", "context", "suite", "fdescribe", "xdescribe"})
_TEST_NAMES = frozenset({"it", "test", "specify", "fit", "xit", "xtest"})
HOOK_NAMES = frozenset({"beforeEach", "beforeAll", "afterEach", "afterAll", "before", "after"})
# Phần đuôi chỉ đổi cách chạy, không đổi loại: `it.only`, `test.describe.serial`...
_MODIFIERS = frozenset({"only", "skip", "concurrent", "todo", "failing", "serial", "parallel",
                        "fixme", "slow", "each", "sequential", "shuffle", "runIf", "skipIf"})
_FUNCTIONS = frozenset({"arrow_function", "function_expression", "function"})


@dataclass(frozen=True, slots=True)
class TestCall:
    kind: str  # DESCRIBE | TEST | HOOK
    title: str | None  # None: tiêu đề không phải chuỗi cố định
    callback: ts.Node | None
    hook: str = ""  # tên hook với HOOK


def _chain(node: ts.Node) -> list[str] | None:
    """`test.describe.only` -> ["test", "describe", "only"]; None nếu không phải chuỗi tên."""
    if node.type == "identifier":
        return [_text(node)]
    if node.type == "member_expression":
        obj = node.child_by_field_name("object")
        prop = node.child_by_field_name("property")
        if obj is None or prop is None:
            return None
        head = _chain(obj)
        return None if head is None else [*head, _text(prop)]
    if node.type == "call_expression":
        # `.each(table)(title, fn)`: phần được gọi là kết quả của `.each(...)`.
        fn = node.child_by_field_name("function")
        return None if fn is None else _chain(fn)
    return None


def _text(node: ts.Node) -> str:
    return (node.text or b"").decode("utf-8", "replace")


def _kind(chain: list[str]) -> tuple[str, str] | None:
    root, rest = chain[0], chain[1:]
    if root == "test" and rest and rest[0] in HOOK_NAMES:  # Playwright: test.beforeEach
        return (HOOK, rest[0]) if all(p in _MODIFIERS for p in rest[1:]) else None
    if root == "test" and rest and rest[0] == "describe":  # Playwright: test.describe
        return (DESCRIBE, "") if all(p in _MODIFIERS for p in rest[1:]) else None
    if not all(p in _MODIFIERS for p in rest):
        return None  # `test.step`, `test.use`, `it.something()`
    if root in _DESCRIBE_NAMES:
        return DESCRIBE, ""
    if root in _TEST_NAMES:
        return TEST, ""
    if root in HOOK_NAMES and not rest:
        return HOOK, root
    return None


def literal_string(node: ts.Node) -> str | None:
    """Giá trị của chuỗi cố định hoặc template literal không có biểu thức; None nếu khác."""
    if node.type == "string":
        return "".join(_text(c) for c in node.named_children
                       if c.type in ("string_fragment", "escape_sequence"))
    if node.type == "template_string":
        if any(c.type == "template_substitution" for c in node.named_children):
            return None
        return "".join(_text(c) for c in node.named_children
                       if c.type in ("string_fragment", "escape_sequence"))
    return None


def classify(call: ts.Node) -> TestCall | None:
    """Lời gọi `call_expression` là describe, bài test hay hook; None nếu không phải."""
    fn = call.child_by_field_name("function")
    if fn is None:
        return None
    chain = _chain(fn)
    if not chain:
        return None
    found = _kind(chain)
    if found is None:
        return None
    kind, hook = found
    args_node = call.child_by_field_name("arguments")
    args = list(args_node.named_children) if args_node is not None else []
    args = [a for a in args if a.type != "comment"]
    callback = next((a for a in args if a.type in _FUNCTIONS), None)
    title: str | None = None
    if kind == HOOK and not args:
        return None  # `before()` không đối số: hàm thường cùng tên, không phải hook
    if kind != HOOK:
        if callback is None:  # `it("todo")`, `describe.each` chưa gọi: không phải khối test
            return None
        title = literal_string(args[0]) if args and args[0] is not callback else None
    return TestCall(kind, title, callback, hook)
