"""Parse một file Python bằng tree-sitter và trích xuất định nghĩa, import, lời gọi, biến.

Chỉ giữ tên, số dòng và đường dẫn tương đối. Text của lời gọi chỉ được giữ khi
`keep_call_text=True` (dùng cho lệnh `sample`, kết quả là dữ liệu cục bộ).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

import tree_sitter_python as tsp
from tree_sitter import Language, Node, Parser, Tree

PY_LANGUAGE = Language(tsp.language())

# Kiểu lời gọi theo hình dạng biểu thức được gọi.
CALL_NAME = "name"  # f(...)
CALL_ATTR = "attr"  # a.b.c(...), gốc là một identifier
CALL_SUPER = "super"  # super().m(...)
CALL_EXPR = "expr"  # x[0].m(...), f().m(...): không biết gốc
CALL_DYNAMIC = "dynamic"  # f()(...), x[0](...), lambda: không có tên

_MAX_CALL_TEXT = 160


def new_parser() -> Parser:
    return Parser(PY_LANGUAGE)


@dataclass(slots=True)
class Definition:
    id: str
    name: str
    kind: str  # "class" | "function" | "method"
    parent_id: str  # id của phạm vi chứa (module, class hoặc hàm)
    module_id: str
    line: int
    first_param: str | None = None  # thường là self/cls với method
    bases: list[tuple[str, ...]] = field(default_factory=list)  # chỉ với class


@dataclass(frozen=True, slots=True)
class CallShape:
    """Hình dạng biểu thức được gọi, không kèm đối số."""

    kind: str  # một trong CALL_*
    chain: tuple[str, ...]  # ("self", "foo") với self.foo(); tên attribute với CALL_EXPR
    # Với CALL_EXPR có gốc là một lời gọi khác (f(x).m()): hình dạng của lời gọi gốc.
    receiver: CallShape | None = None


@dataclass(frozen=True, slots=True)
class Assigned:
    """Vế phải của phép gán đơn giản: `x = a.b` (is_call=False) hoặc `x = a.b(...)`."""

    is_call: bool
    shape: CallShape


@dataclass(slots=True)
class Call:
    caller_id: str  # id phạm vi chứa lời gọi
    line: int
    kind: str  # một trong CALL_*
    chain: tuple[str, ...]
    receiver: CallShape | None = None
    text: str | None = None


@dataclass(slots=True)
class FileResult:
    rel_path: str
    module_id: str
    is_package: bool
    has_error: bool
    lines: int
    definitions: list[Definition] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    # tên cục bộ -> tên đầy đủ tuyệt đối, ví dụ {"np": "numpy", "Flask": "flask.app.Flask"}
    imports: dict[str, str] = field(default_factory=dict)
    star_imports: list[str] = field(default_factory=list)
    import_statements: int = 0
    imported_names: int = 0
    module_variables: int = 0
    parameters: int = 0
    local_variables: int = 0
    # tên tham số và biến cục bộ theo id hàm, dùng khi resolve
    function_locals: dict[str, frozenset[str]] = field(default_factory=dict)
    # Phép gán đơn giản theo id phạm vi: `x = a.b` (bí danh) hoặc `x = f(...)` (kết quả lời gọi).
    # Dùng để đoán kiểu của receiver; phép gán sau cùng trong phạm vi được giữ.
    assignments: dict[str, dict[str, Assigned]] = field(default_factory=dict)


def module_id_for(rel_path: str) -> tuple[str, bool]:
    """Đổi đường dẫn tương đối thành tên module có chấm. Trả về (module_id, is_package)."""
    parts = list(PurePosixPath(rel_path).with_suffix("").parts)
    is_package = bool(parts) and parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return (".".join(parts) or "<root>"), is_package


def count_lines(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _text(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def _one_line(node: Node) -> str:
    text = " ".join(_text(node).split())
    return text if len(text) <= _MAX_CALL_TEXT else text[: _MAX_CALL_TEXT - 3] + "..."


def target_names(node: Node | None) -> list[str]:
    """Các tên được gán ở vế trái (bỏ qua a.b = ..., a[i] = ...)."""
    if node is None:
        return []
    if node.type == "identifier":
        return [_text(node)]
    if node.type in ("pattern_list", "tuple_pattern", "list_pattern", "list_splat_pattern",
                     "parenthesized_expression", "tuple", "list", "as_pattern_target"):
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
            names.append(_text(child))
        elif child.type in ("default_parameter", "typed_default_parameter"):
            names.extend(target_names(child.child_by_field_name("name")))
        elif child.type in ("typed_parameter", "list_splat_pattern", "dictionary_splat_pattern"):
            for sub in child.named_children:
                if sub.type == "identifier":
                    names.append(_text(sub))
                    break
                if sub.type in ("list_splat_pattern", "dictionary_splat_pattern"):
                    names.extend(target_names(sub))
                    break
    return names


def dotted_chain(node: Node | None) -> tuple[str, ...] | None:
    """`a.b.c` -> ("a", "b", "c"); None nếu không phải chuỗi identifier thuần."""
    if node is None:
        return None
    if node.type == "identifier":
        return (_text(node),)
    if node.type == "attribute":
        base = dotted_chain(node.child_by_field_name("object"))
        attr = node.child_by_field_name("attribute")
        if base is None or attr is None:
            return None
        return base + (_text(attr),)
    return None


def describe_callee(fn: Node | None, depth: int = 0) -> CallShape:
    if fn is None:
        return CallShape(CALL_DYNAMIC, ())
    if fn.type == "identifier":
        return CallShape(CALL_NAME, (_text(fn),))
    if fn.type == "attribute":
        chain = dotted_chain(fn)
        if chain is not None:
            return CallShape(CALL_ATTR, chain)
        # Tìm phần gốc không phải identifier: super().x hoặc biểu thức bất kỳ.
        attrs: list[str] = []
        node: Node | None = fn
        while node is not None and node.type == "attribute":
            attrs.append(_text(node.child_by_field_name("attribute")))
            node = node.child_by_field_name("object")
        attrs.reverse()
        if (node is not None and node.type == "call"
                and _text(node.child_by_field_name("function")) == "super"):
            return CallShape(CALL_SUPER, tuple(attrs))
        receiver = None
        if node is not None and node.type == "call" and depth < 8:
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


@dataclass(slots=True)
class _Scope:
    id: str
    kind: str  # "module" | "class" | "function"
    params: set[str] = field(default_factory=set)
    locals: set[str] = field(default_factory=set)
    declared_global: set[str] = field(default_factory=set)


class _Extractor:
    def __init__(self, result: FileResult, keep_call_text: bool) -> None:
        self.r = result
        self.keep_call_text = keep_call_text
        self.module_vars: set[str] = set()

    def run(self, root: Node) -> None:
        module_scope = _Scope(self.r.module_id, "module")
        stack: list[tuple[Node, _Scope]] = [(root, module_scope)]
        function_scopes: list[_Scope] = []
        while stack:
            node, scope = stack.pop()
            t = node.type
            if t in ("function_definition", "class_definition"):
                inner = self._definition(node, scope, stack)
                if inner.kind == "function":
                    function_scopes.append(inner)
                continue
            if t == "call":
                self._call(node, scope)
            elif t in ("import_statement", "import_from_statement"):
                self._import(node)
            elif t == "assignment":
                self._assign(node.child_by_field_name("left"), scope)
                self._record_assignment(node, scope)
            elif t in ("augmented_assignment", "for_statement"):
                self._assign(node.child_by_field_name("left"), scope)
            elif t == "as_pattern_target":
                self._assign(node, scope)
            elif t == "named_expression":
                self._assign(node.child_by_field_name("name"), scope)
            elif t in ("global_statement", "nonlocal_statement"):
                scope.declared_global.update(_text(c) for c in node.named_children)
            # Đẩy con theo thứ tự ngược để duyệt đúng thứ tự xuất hiện.
            for child in reversed(node.children):
                stack.append((child, scope))

        self.r.module_variables = len(self.module_vars)
        for fs in function_scopes:
            local_vars = fs.locals - fs.params - fs.declared_global
            self.r.parameters += len(fs.params)
            self.r.local_variables += len(local_vars)
            self.r.function_locals[fs.id] = frozenset(fs.params | local_vars)

    def _definition(self, node: Node, scope: _Scope,
                    stack: list[tuple[Node, _Scope]]) -> _Scope:
        name = _text(node.child_by_field_name("name"))
        def_id = f"{scope.id}.{name}"
        line = node.start_point[0] + 1
        if node.type == "class_definition":
            kind = "class"
            bases: list[tuple[str, ...]] = []
            supers = node.child_by_field_name("superclasses")
            if supers is not None:
                for arg in supers.named_children:
                    chain = dotted_chain(arg)
                    if chain is not None:
                        bases.append(chain)
                # Biểu thức trong danh sách lớp cha được tính ở phạm vi ngoài.
                stack.append((supers, scope))
            definition = Definition(def_id, name, kind, scope.id, self.r.module_id, line,
                                    bases=bases)
            inner = _Scope(def_id, "class")
        else:
            kind = "method" if scope.kind == "class" else "function"
            params_node = node.child_by_field_name("parameters")
            params = parameter_names(params_node)
            definition = Definition(def_id, name, kind, scope.id, self.r.module_id, line,
                                    first_param=params[0] if params else None)
            inner = _Scope(def_id, "function", params=set(params))
            # Giá trị mặc định và annotation được tính ở phạm vi ngoài.
            for field_name in ("parameters", "return_type"):
                child = node.child_by_field_name(field_name)
                if child is not None:
                    stack.append((child, scope))
        if scope.kind == "function":
            scope.locals.add(name)
        self.r.definitions.append(definition)
        body = node.child_by_field_name("body")
        if body is not None:
            stack.append((body, inner))
        return inner

    def _call(self, node: Node, scope: _Scope) -> None:
        shape = describe_callee(node.child_by_field_name("function"))
        text = _one_line(node) if self.keep_call_text else None
        self.r.calls.append(Call(scope.id, node.start_point[0] + 1, shape.kind, shape.chain,
                                 shape.receiver, text))

    def _record_assignment(self, node: Node, scope: _Scope) -> None:
        left, right = node.child_by_field_name("left"), node.child_by_field_name("right")
        if left is None or right is None or left.type != "identifier":
            return
        if right.type == "call":
            value = Assigned(True, describe_callee(right.child_by_field_name("function")))
        else:
            chain = dotted_chain(right)
            if chain is None:
                return
            value = Assigned(False, CallShape(CALL_ATTR if len(chain) > 1 else CALL_NAME, chain))
        self.r.assignments.setdefault(scope.id, {})[_text(left)] = value

    def _assign(self, left: Node | None, scope: _Scope) -> None:
        names = target_names(left)
        if scope.kind == "function":
            scope.locals.update(names)
        elif scope.kind == "module":
            self.module_vars.update(names)

    def _import(self, node: Node) -> None:
        self.r.import_statements += 1
        if node.type == "import_statement":
            for item in node.children_by_field_name("name"):
                if item.type == "aliased_import":
                    target = _text(item.child_by_field_name("name"))
                    local = _text(item.child_by_field_name("alias"))
                else:
                    target = _text(item)
                    local = target.split(".")[0]
                    target = local  # `import a.b` chỉ gắn tên `a`
                self.r.imports[local] = target
                self.r.imported_names += 1
            return

        module_node = node.child_by_field_name("module_name")
        if module_node is not None and module_node.type == "relative_import":
            level = 0
            dotted = ""
            for child in module_node.children:
                if child.type == "import_prefix":
                    level = _text(child).count(".")
                elif child.type == "dotted_name":
                    dotted = _text(child)
            base = resolve_relative(self.r.module_id, self.r.is_package, level, dotted)
        else:
            base = _text(module_node)

        if any(c.type == "wildcard_import" for c in node.children):
            self.r.star_imports.append(base)
            self.r.imported_names += 1
            return
        for item in node.children_by_field_name("name"):
            if item.type == "aliased_import":
                name = _text(item.child_by_field_name("name"))
                local = _text(item.child_by_field_name("alias"))
            else:
                name = _text(item)
                local = name
            self.r.imports[local] = f"{base}.{name}" if base else name
            self.r.imported_names += 1


def parse(parser: Parser, data: bytes) -> Tree:
    return parser.parse(data)


def extract(tree: Tree, rel_path: str, data: bytes,
            keep_call_text: bool = False) -> FileResult:
    module_id, is_package = module_id_for(rel_path)
    result = FileResult(rel_path=rel_path, module_id=module_id, is_package=is_package,
                        has_error=tree.root_node.has_error, lines=count_lines(data))
    _Extractor(result, keep_call_text).run(tree.root_node)
    return result


def extract_source(source: str | bytes, rel_path: str = "mod.py",
                   keep_call_text: bool = False) -> FileResult:
    """Tiện cho test: parse và trích xuất trực tiếp từ một chuỗi code."""
    data = source.encode("utf-8") if isinstance(source, str) else source
    return extract(new_parser().parse(data), rel_path, data, keep_call_text)
