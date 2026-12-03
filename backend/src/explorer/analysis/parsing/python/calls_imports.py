"""Hình dạng lời gọi hàm và cách đọc câu lệnh import."""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_sitter import Node

from .ts import node_text

# Kiểu lời gọi theo hình dạng biểu thức được gọi.
CALL_NAME = "name"  # f(...)
CALL_ATTR = "attr"  # a.b.c(...), gốc là một identifier
CALL_SUPER = "super"  # super().m(...)
CALL_EXPR = "expr"  # x[0].m(...), f().m(...): không biết gốc
CALL_DYNAMIC = "dynamic"  # f()(...), x[0](...), lambda: không có tên

_MAX_RECEIVER_DEPTH = 8


@dataclass(frozen=True, slots=True)
class CallShape:
    """Hình dạng biểu thức được gọi, không kèm đối số."""

    kind: str  # một trong CALL_*
    chain: tuple[str, ...]  # ("self", "foo") với self.foo(); tên attribute với CALL_EXPR
    # Với CALL_EXPR có gốc là một lời gọi khác (f(x).m()): hình dạng của lời gọi gốc.
    receiver: CallShape | None = None


@dataclass(frozen=True, slots=True)
class Assigned:
    """Vế phải của phép gán đơn giản: `x = a.b` (is_call=False), `x = a.b(...)`, hoặc một
    literal `x = {}` (khi đó `literal` là tên kiểu builtin và `shape` rỗng)."""

    is_call: bool
    shape: CallShape
    literal: str | None = None  # "dict", "list", "str"...: kiểu của literal ở vế phải


# Literal ở vế phải -> kiểu builtin. Không gồm None/True/False: `x = None` rồi gán lại sau
# là mẫu phổ biến, và None không có method để gọi.
_LITERAL_TYPES = {
    "dictionary": "dict",
    "dictionary_comprehension": "dict",
    "list": "list",
    "list_comprehension": "list",
    "set": "set",
    "set_comprehension": "set",
    "tuple": "tuple",
    "expression_list": "tuple",  # x = 1, 2
    "integer": "int",
    "float": "float",
}


def literal_type(node: Node) -> str | None:
    """Kiểu builtin của một literal (`{}` -> "dict", `b""` -> "bytes"), None nếu không phải."""
    if node.type in ("string", "concatenated_string"):
        first = node if node.type == "string" else node.named_children[0]
        text = node_text(first)
        prefix = text[: len(text) - len(text.lstrip("rRbBfFuUtT"))]
        return "bytes" if "b" in prefix.lower() else "str"
    return _LITERAL_TYPES.get(node.type)


@dataclass(slots=True)
class Reference:
    """Tên được dùng như giá trị, không phải được gọi: đối số của một lời gọi
    (`Depends(get_scope)`, `set_defaults(func=cmd_seed)`) hoặc giá trị trả về (`return inner`).
    Nếu tên đó là một hàm của repo thì hàm được dùng dù không có lời gọi trực tiếp."""

    scope_id: str  # id phạm vi chứa chỗ dùng
    line: int
    chain: tuple[str, ...]


@dataclass(slots=True)
class Call:
    caller_id: str  # id phạm vi chứa lời gọi
    line: int
    kind: str  # một trong CALL_*
    chain: tuple[str, ...]
    receiver: CallShape | None = None
    # Đối số đầu là chuỗi literal, chỉ ghi với lời gọi MCP theo tên (`call_tool("x")`,
    # `read_resource("uri")`, `get_prompt("x")`).
    first_str: str | None = None


@dataclass(slots=True)
class ImportBindings:
    """Kết quả đọc một câu lệnh import."""

    # tên cục bộ -> tên đầy đủ tuyệt đối, ví dụ {"np": "numpy", "Flask": "flask.app.Flask"}
    names: dict[str, str] = field(default_factory=dict)
    star: str | None = None  # module của `from x import *`
    # `import a.b.c` (không `as`): chỉ gắn tên `a`, nhưng file `a/b/c.py` vẫn được import.
    modules: list[str] = field(default_factory=list)


def dotted_chain(node: Node | None) -> tuple[str, ...] | None:
    """`a.b.c` -> ("a", "b", "c"); None nếu không phải chuỗi identifier thuần."""
    if node is None:
        return None
    if node.type == "identifier":
        return (node_text(node),)
    if node.type == "attribute":
        base = dotted_chain(node.child_by_field_name("object"))
        attr = node.child_by_field_name("attribute")
        if base is None or attr is None:
            return None
        return base + (node_text(attr),)
    return None


def decorator_name(node: Node) -> str:
    """Tên một `decorator`, bỏ đối số: `@mcp.tool()` -> "mcp.tool", `@staticmethod` ->
    "staticmethod". Biểu thức khác (`@handlers[0]`) giữ text, gộp khoảng trắng, tối đa 80."""
    expr = node.named_children[0] if node.named_children else None
    if expr is not None and expr.type == "call":
        expr = expr.child_by_field_name("function")
    chain = dotted_chain(expr)
    if chain is not None:
        return ".".join(chain)
    return " ".join(node_text(expr).split())[:80]


def describe_callee(fn: Node | None, depth: int = 0) -> CallShape:
    if fn is None:
        return CallShape(CALL_DYNAMIC, ())
    if fn.type == "identifier":
        return CallShape(CALL_NAME, (node_text(fn),))
    if fn.type == "attribute":
        chain = dotted_chain(fn)
        if chain is not None:
            return CallShape(CALL_ATTR, chain)
        # Tìm phần gốc không phải identifier: super().x hoặc biểu thức bất kỳ.
        attrs: list[str] = []
        node: Node | None = fn
        while node is not None and node.type == "attribute":
            attrs.append(node_text(node.child_by_field_name("attribute")))
            node = node.child_by_field_name("object")
        attrs.reverse()
        if (node is not None and node.type == "call"
                and node_text(node.child_by_field_name("function")) == "super"):
            return CallShape(CALL_SUPER, tuple(attrs))
        receiver = None
        if node is not None and node.type == "call" and depth < _MAX_RECEIVER_DEPTH:
            receiver = describe_callee(node.child_by_field_name("function"), depth + 1)
        return CallShape(CALL_EXPR, tuple(attrs), receiver)
    return CallShape(CALL_DYNAMIC, ())


def resolve_relative(module_id: str, is_package: bool, level: int, name: str) -> str:
    """Đổi import tương đối (`from ..a import b`) thành tên tuyệt đối."""
    parts = [] if module_id == "<root>" else module_id.split(".")
    package = parts if is_package else parts[:-1]
    keep = len(package) - (level - 1)
    base = package[: max(keep, 0)]
    if name:
        base = base + name.split(".")
    return ".".join(base)


def read_import(node: Node, module_id: str, is_package: bool) -> ImportBindings:
    """Đọc `import_statement` hoặc `import_from_statement`."""
    out = ImportBindings()
    if node.type == "import_statement":
        for item in node.children_by_field_name("name"):
            if item.type == "aliased_import":
                target = node_text(item.child_by_field_name("name"))
                local = node_text(item.child_by_field_name("alias"))
            else:
                local = node_text(item).split(".")[0]
                target = local  # `import a.b` chỉ gắn tên `a`
                if node_text(item) != local:
                    out.modules.append(node_text(item))
            out.names[local] = target
        return out

    module_node = node.child_by_field_name("module_name")
    if module_node is not None and module_node.type == "relative_import":
        level = 0
        dotted = ""
        for child in module_node.children:
            if child.type == "import_prefix":
                level = node_text(child).count(".")
            elif child.type == "dotted_name":
                dotted = node_text(child)
        base = resolve_relative(module_id, is_package, level, dotted)
    else:
        base = node_text(module_node)

    if any(c.type == "wildcard_import" for c in node.children):
        out.star = base
        return out
    for item in node.children_by_field_name("name"):
        if item.type == "aliased_import":
            name = node_text(item.child_by_field_name("name"))
            local = node_text(item.child_by_field_name("alias"))
        else:
            name = node_text(item)
            local = name
        out.names[local] = f"{base}.{name}" if base else name
    return out
