"""Đọc type annotation thành chuỗi tên kiểu để resolver đoán kiểu của receiver.

Kết quả là tuple tên có chấm (`("RepoScope",)`, `("pkg", "mod", "Foo")`), hoặc union
`("|", "X", "Y")` khi có nhiều kiểu khác None. None nghĩa là không dùng được để đoán kiểu
(None, container như `list[T]`, cú pháp lạ).
"""

from __future__ import annotations

from tree_sitter import Node

from .calls_imports import dotted_chain
from .ts import node_text

UNION = "|"
# Bọc một kiểu mà không đổi nó: lấy đối số đầu.
_WRAPPERS = frozenset({"Annotated", "Optional", "Mapped", "Final", "ClassVar"})
# Container builtin: biến vẫn là list/dict... (method của nó là method builtin), chỉ không
# biết kiểu phần tử. `List[Foo]` -> ("list",).
_BUILTIN_CONTAINERS = {
    "list": "list", "List": "list", "set": "set", "Set": "set", "frozenset": "frozenset",
    "FrozenSet": "frozenset", "dict": "dict", "Dict": "dict", "tuple": "tuple", "Tuple": "tuple",
}
# Kiểu trừu tượng hoặc callable: không biết kiểu cụ thể của biến, không suy tiếp.
_OPAQUE = frozenset({
    "Iterator", "Iterable", "Sequence", "Mapping", "MutableMapping", "Generator",
    "AsyncIterator", "AsyncGenerator", "Callable", "type", "Type",
})
# Gốc subscript cho biết phép gán không chú thích ở cấp module/class là alias kiểu
# (`ScopeDep = Annotated[RepoScope, Depends(...)]`), không phải lấy phần tử (`CONFIG["a"]`).
ALIAS_ROOTS = _WRAPPERS | {"Union"}


def _union(items: list[tuple[str, ...]]) -> tuple[str, ...] | None:
    """Gộp các kiểu khác None thành một kiểu, hoặc union phẳng nếu có từ hai kiểu."""
    parts: list[str] = []
    for item in items:
        names = list(item[1:]) if item[0] == UNION else [".".join(item)]
        parts.extend(n for n in names if n not in parts)
    if not parts:
        return None
    if len(parts) == 1:
        return tuple(parts[0].split("."))
    return (UNION, *parts)


def _generic(base: Node | None, args: list[Node]) -> tuple[str, ...] | None:
    chain = dotted_chain(base)
    if not chain:
        return None
    name = chain[-1]
    if name in _BUILTIN_CONTAINERS:
        return (_BUILTIN_CONTAINERS[name],)
    if name in _OPAQUE:
        return None
    if not args:
        return chain
    if name in _WRAPPERS:
        return unwrap_type_node(args[0])
    if name == "Union":
        return _union([t for a in args if (t := unwrap_type_node(a)) is not None])
    return chain  # Generic do người dùng tự định nghĩa: `Repo[Foo]` -> Repo


def unwrap_type_node(node: Node | None) -> tuple[str, ...] | None:
    """Chuỗi tên kiểu của một node annotation (xem docstring module)."""
    if node is None:
        return None
    t = node.type
    if t == "type":
        return unwrap_type_node(node.named_children[0]) if node.named_children else None
    if t == "identifier":
        text = node_text(node)
        return None if text in ("None", "NoneType") else (text,)
    if t == "attribute":
        return dotted_chain(node)
    if t == "string":
        # Forward ref: chỉ nhận tên có chấm, bỏ qua chuỗi chứa cú pháp (`"list[Foo]"`).
        text = node_text(node).strip("'\"")
        parts = text.split(".")
        return tuple(parts) if text and all(p.isidentifier() for p in parts) else None
    if t == "binary_operator":
        sides = [unwrap_type_node(node.child_by_field_name(f)) for f in ("left", "right")]
        return _union([s for s in sides if s is not None])
    if t == "generic_type":
        children = node.named_children
        args = children[1].named_children if len(children) > 1 else []
        return _generic(children[0] if children else None, list(args))
    if t == "subscript":
        children = node.named_children
        return _generic(children[0] if children else None, list(children[1:]))
    return None


def is_type_alias_value(node: Node | None) -> bool:
    """Vế phải của phép gán không chú thích có phải alias kiểu không: chỉ nhận subscript có
    gốc là `Annotated`, `Optional`, `Union`, `Mapped`... Biểu thức `A | B` hay `d["k"]` có
    thể là dữ liệu bình thường nên không nhận."""
    if node is None or node.type not in ("subscript", "generic_type"):
        return False
    base = node.named_children[0] if node.named_children else None
    chain = dotted_chain(base)
    return chain is not None and chain[-1] in ALIAS_ROOTS
