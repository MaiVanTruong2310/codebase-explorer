"""MCP: hàm đăng ký với server (`@mcp.tool()`, `@mcp.resource("uri")`, `@mcp.prompt()`) và
lời gọi từ client theo tên (`session.call_tool("x")`, `read_resource("uri")`, `get_prompt("x")`).

Lời gọi đi qua giao thức MCP (stdio hoặc HTTP, thường sang tiến trình khác), không phải lời
gọi Python, nên resolve thông thường không thấy. Đồ thị nối hai phía qua một node ảo theo loại
và khóa (ý tưởng node Route của codebase-memory-mcp, tự cài đặt lại): nơi gọi -> node MCP ->
hàm xử lý. Không đoán server nào nhận lời gọi: client chọn server khi chạy, và nhiều server có
thể cùng đăng ký một tên.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tree_sitter import Node

from .calls_imports import dotted_chain
from .ts import node_text

TOOL = "tool"
RESOURCE = "resource"
PROMPT = "prompt"

# Method của ClientSession -> loại MCP mà nó gọi.
CLIENT_METHODS = {"call_tool": TOOL, "read_resource": RESOURCE, "get_prompt": PROMPT}
# Tên tham số keyword chứa khóa trong decorator đăng ký (`@mcp.tool(name="x")`).
_KEY_KEYWORD = {TOOL: "name", RESOURCE: "uri", PROMPT: "name"}


@dataclass(frozen=True, slots=True)
class McpHandler:
    """Hàm được đăng ký với server MCP: loại và khóa (tên tool/prompt, URI hoặc mẫu URI)."""

    kind: str
    key: str


def string_literal(node: Node | None) -> str | None:
    """Nội dung một chuỗi literal không có biểu thức nội suy (`"x"`, `'x'`), None nếu không phải."""
    if node is None or node.type != "string":
        return None
    if any(c.type == "interpolation" for c in node.children):
        return None
    return "".join(node_text(c) for c in node.children
                   if c.type in ("string_content", "escape_sequence"))


def first_string_arg(call: Node) -> str | None:
    """Đối số vị trí đầu tiên của một lời gọi nếu là chuỗi literal: `f("x", 1)` -> "x"."""
    args = call.child_by_field_name("arguments")
    if args is None:
        return None
    for child in args.named_children:
        if child.type == "comment":
            continue
        return string_literal(child)  # chỉ xét đối số đầu (kể cả khi là keyword: None)
    return None


def mcp_handler(decorator: Node, func_name: str) -> McpHandler | None:
    """Nếu `decorator` đăng ký hàm với server MCP thì trả về loại và khóa, None nếu không.

    - `@mcp.tool()`, `@mcp.prompt()`: khóa là tên hàm, hoặc `name="x"`, hoặc chuỗi đầu `("x")`.
    - `@mcp.resource("uri")`: khóa là URI (bắt buộc), có thể là mẫu `weather://{city}`.

    Chỉ nhận dạng `<đối tượng>.<loại>` (FastMCP, Server). `@tool` trần thường là LangChain:
    agent gọi tool đó, không qua `call_tool`. Khóa truyền bằng biến thì không biết: None.
    """
    expr = decorator.named_children[0] if decorator.named_children else None
    call = expr if expr is not None and expr.type == "call" else None
    chain = dotted_chain(call.child_by_field_name("function") if call is not None else expr)
    if chain is None or len(chain) < 2 or chain[-1] not in _KEY_KEYWORD:
        return None
    kind = chain[-1]
    default = None if kind == RESOURCE else func_name
    args = call.child_by_field_name("arguments") if call is not None else None
    positional = [a for a in args.named_children if a.type != "comment"] if args else []
    for i, arg in enumerate(positional):
        if arg.type == "keyword_argument":
            if node_text(arg.child_by_field_name("name")) == _KEY_KEYWORD[kind]:
                key = string_literal(arg.child_by_field_name("value"))
                return McpHandler(kind, key) if key else None
        elif i == 0 and arg.type == "string":
            key = string_literal(arg)
            return McpHandler(kind, key) if key else None
    return McpHandler(kind, default) if default else None


def uri_matches(template: str, uri: str) -> bool:
    """URI cụ thể có khớp URI hoặc mẫu URI của resource không: `weather://{city}` khớp
    `weather://Hanoi` nhưng không khớp `weather://Hanoi/today`."""
    if "{" not in template:
        return template == uri
    pattern = "".join("[^/]+" if part.startswith("{") else re.escape(part)
                      for part in re.split(r"(\{[^{}]+\})", template) if part)
    return re.fullmatch(pattern, uri) is not None
