"""Tên được gán ở vế trái và tên tham số.

Core chỉ dùng các tên này để biết lời gọi `x()` là gọi biến cục bộ (không resolve
được tĩnh). Chưa lưu biến và cạnh READS/WRITES.
"""

from __future__ import annotations

from tree_sitter import Node

from .ts import node_text


def target_names(node: Node | None) -> list[str]:
    """Các tên được gán ở vế trái (bỏ qua a.b = ..., a[i] = ...)."""
    if node is None:
        return []
    if node.type == "identifier":
        return [node_text(node)]
    # `dictionary_splat_pattern`: `**kwargs` (cả `**kwargs: T`).
    if node.type in ("pattern_list", "tuple_pattern", "list_pattern", "list_splat_pattern",
                     "dictionary_splat_pattern", "parenthesized_expression", "tuple", "list",
                     "as_pattern_target"):
        names: list[str] = []
        for child in node.named_children:
            names.extend(target_names(child))
        return names
    return []


def parameter_names(params: Node | None) -> list[str]:
    if params is None:
        return []
    names: list[str] = []
    for child in params.named_children:
        if child.type == "identifier":
            names.append(node_text(child))
        elif child.type in ("default_parameter", "typed_default_parameter"):
            names.extend(target_names(child.child_by_field_name("name")))
        elif child.type in ("typed_parameter", "list_splat_pattern", "dictionary_splat_pattern"):
            for sub in child.named_children:
                if sub.type == "identifier":
                    names.append(node_text(sub))
                    break
                if sub.type in ("list_splat_pattern", "dictionary_splat_pattern"):
                    names.extend(target_names(sub))
                    break
    return names
