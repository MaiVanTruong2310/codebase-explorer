"""Duyệt cây cú pháp của một file và điền `FileResult`."""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_sitter import Node, Tree

from .annotations import is_type_alias_value, unwrap_type_node
from .calls_imports import (
    CALL_ATTR,
    CALL_NAME,
    Assigned,
    Call,
    CallShape,
    Reference,
    decorator_name,
    describe_callee,
    dotted_chain,
    literal_type,
    read_import,
)
from .mcp import CLIENT_METHODS as MCP_CLIENT_METHODS
from .mcp import first_string_arg, mcp_handler
from .nodes import CLASS, FUNCTION, METHOD, Definition, FileResult, count_lines, module_id_for
from .ts import new_parser, node_text
from .variables import parameter_names, target_names


def typed_parameters(params: Node | None) -> list[tuple[str, Node]]:
    """(tên, node kiểu) của các tham số có annotation: `x: T`, `x: T = v`. Bỏ qua `*a: T`
    và `**k: T`, vì khi đó `a` là tuple và `k` là dict, không phải T."""
    out: list[tuple[str, Node]] = []
    for c in params.named_children if params is not None else []:
        if c.type == "typed_default_parameter":
            name_node = c.child_by_field_name("name")
        elif c.type == "typed_parameter":
            name_node = c.named_children[0] if c.named_children else None
        else:
            continue
        type_node = c.child_by_field_name("type")
        if name_node is not None and name_node.type == "identifier" and type_node is not None:
            out.append((node_text(name_node), type_node))
    return out


# Cha của identifier là chỗ đặt tên (tham số, đích gán nhiều tên), không phải lần dùng.
_BINDING_PARENTS = frozenset({
    "parameters", "lambda_parameters", "typed_parameter", "list_splat_pattern",
    "dictionary_splat_pattern", "pattern_list", "tuple_pattern", "list_pattern",
    "as_pattern_target"})
# Loại cha -> các field mà con ở đó là tên được đặt, tên đang gọi hoặc nhãn, không phải giá
# trị: đích gán, tên keyword argument, tên tham số có giá trị mặc định, callee, tên thuộc tính
# sau dấu chấm.
_NON_VALUE_FIELDS: dict[str, tuple[str, ...]] = {
    "assignment": ("left",), "augmented_assignment": ("left",), "for_statement": ("left",),
    "for_in_clause": ("left",), "named_expression": ("name",), "keyword_argument": ("name",),
    "default_parameter": ("name",), "typed_default_parameter": ("name",),
    "call": ("function",), "attribute": ("attribute",)}


def _is_value_name(node: Node) -> bool:
    """`identifier`/`attribute` ở vị trí giá trị: được nhắc tới mà không bị gọi và không phải
    chỗ đặt tên. Ví dụ `Depends(dep)`, `{"k": f}`, `return f`, `x = f`, `[f, g]`, `@deco`,
    `a if c else f`, `cb=self.on_done`.

    Ý tưởng "mọi lần nhắc tới không phải lời gọi đều là một lần dùng" lấy từ cạnh USAGE của
    codebase-memory-mcp (`extract_usages.c`, xem docs/reference-codebase-memory-mcp.md); quy
    tắc vị trí và cài đặt là của dự án này."""
    parent = node.parent
    if parent is None:
        return True
    if parent.type in _BINDING_PARENTS:
        return False
    for field_name in _NON_VALUE_FIELDS.get(parent.type, ()):
        child = parent.child_by_field_name(field_name)
        if child is not None and child.id == node.id:
            return False
    return True


@dataclass(slots=True)
class _Scope:
    id: str
    kind: str  # "module" | "class" | "function"
    params: set[str] = field(default_factory=set)
    locals: set[str] = field(default_factory=set)
    declared_global: set[str] = field(default_factory=set)


class _Extractor:
    def __init__(self, result: FileResult) -> None:
        self.r = result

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
            if t in ("identifier", "attribute"):
                chain = dotted_chain(node)
                if chain is not None:
                    # Cả chuỗi `a.b.c` là một lần dùng; không ghi thêm `a`, `a.b`.
                    if _is_value_name(node):
                        self.r.references.append(
                            Reference(scope.id, node.start_point[0] + 1, chain))
                elif t == "attribute":
                    # `f().g`, `a[0].g`: không phải chuỗi tên, duyệt receiver để lấy lời gọi và
                    # tên bên trong. Tên thuộc tính `g` không phải lần dùng.
                    obj = node.child_by_field_name("object")
                    if obj is not None:
                        stack.append((obj, scope))
                continue
            if t == "call":
                self._call(node, scope)
            elif t in ("import_statement", "import_from_statement"):
                self._import(node, scope)
                continue  # tên trong import không phải lần dùng
            elif t == "assignment":
                self._assign(node.child_by_field_name("left"), scope)
                self._record_assignment(node, scope)
                self._record_annotation(node, scope)
            elif t in ("augmented_assignment", "for_statement", "for_in_clause"):
                # `for_in_clause`: biến của comprehension `[fn() for fn in cbs]`. Python 3 cho
                # nó phạm vi riêng; ở đây tính là biến cục bộ của hàm chứa (gần đúng).
                self._assign(node.child_by_field_name("left"), scope)
            elif t == "lambda" and scope.kind == "function":
                # Tham số lambda che tên ở ngoài: `lambda fn: fn()` (gần đúng như trên).
                scope.locals.update(parameter_names(node.child_by_field_name("parameters")))
            elif t == "as_pattern_target":
                self._assign(node, scope)
            elif t == "named_expression":
                self._assign(node.child_by_field_name("name"), scope)
            elif t in ("global_statement", "nonlocal_statement"):
                scope.declared_global.update(node_text(c) for c in node.named_children)
                continue
            # Đẩy con theo thứ tự ngược để duyệt đúng thứ tự xuất hiện.
            for child in reversed(node.children):
                stack.append((child, scope))

        for fs in function_scopes:
            local_vars = fs.locals - fs.params - fs.declared_global
            # Hàm định nghĩa lại cùng id (`@property` + `@x.setter`, chuỗi `@overload`) dùng chung
            # một node: gộp biến cục bộ của mọi bản, không để bản sau ghi đè bản trước.
            prev = self.r.function_locals.get(fs.id, frozenset())
            self.r.function_locals[fs.id] = prev | fs.params | local_vars

    def _definition(self, node: Node, scope: _Scope,
                    stack: list[tuple[Node, _Scope]]) -> _Scope:
        name = node_text(node.child_by_field_name("name"))
        def_id = f"{scope.id}.{name}"
        # Có decorator: node bắt đầu từ decorator đầu tiên, để đoạn code hiển thị gồm cả
        # `@mcp.tool()` (thường là lý do hàm được dùng dù không ai gọi trực tiếp).
        start = node
        decorator_nodes: list[Node] = []
        if node.parent is not None and node.parent.type == "decorated_definition":
            start = node.parent
            decorator_nodes = [d for d in start.named_children if d.type == "decorator"]
        decorators = [decorator_name(d) for d in decorator_nodes]
        line = start.start_point[0] + 1
        end_line = node.end_point[0] + 1
        if node.type == "class_definition":
            bases: list[tuple[str, ...]] = []
            supers = node.child_by_field_name("superclasses")
            if supers is not None:
                for arg in supers.named_children:
                    if arg.type == "subscript":
                        # `BaseRepo[User]`: lớp cha là `BaseRepo`. `Generic[T]` không có
                        # method nào, bỏ qua để không biến lời gọi chưa biết thành external.
                        chain = dotted_chain(arg.child_by_field_name("value"))
                        if chain is not None and chain[-1] == "Generic":
                            continue
                    else:
                        chain = dotted_chain(arg)
                    if chain is not None:
                        bases.append(chain)
                # Biểu thức trong danh sách lớp cha được tính ở phạm vi ngoài.
                stack.append((supers, scope))
            definition = Definition(def_id, name, CLASS, scope.id, self.r.module_id, line,
                                    end_line, bases=bases, decorators=decorators)
            inner = _Scope(def_id, "class")
        else:
            kind = METHOD if scope.kind == "class" else FUNCTION
            params_node = node.child_by_field_name("parameters")
            params = parameter_names(params_node)
            handlers = [h for d in decorator_nodes if (h := mcp_handler(d, name)) is not None]

            ret_chain = unwrap_type_node(node.child_by_field_name("return_type"))
            definition = Definition(def_id, name, kind, scope.id, self.r.module_id, line,
                                    end_line, first_param=params[0] if params else None,
                                    decorators=decorators,
                                    mcp_handler=handlers[0] if handlers else None,
                                    return_type=ret_chain, params=list(params))

            for p_name, t_node in typed_parameters(params_node):
                t_chain = unwrap_type_node(t_node)
                if t_chain is not None:
                    self.r.annotations.setdefault(def_id, {})[p_name] = t_chain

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
        first = None
        if len(shape.chain) >= 2 and shape.chain[-1] in MCP_CLIENT_METHODS:
            first = first_string_arg(node)
        self.r.calls.append(Call(scope.id, node.start_point[0] + 1, shape.kind, shape.chain,
                                 shape.receiver, first))

    def _record_assignment(self, node: Node, scope: _Scope) -> None:
        left, right = node.child_by_field_name("left"), node.child_by_field_name("right")
        if left is None or right is None or left.type != "identifier":
            return
        literal = literal_type(right)
        if right.type == "call":
            value = Assigned(True, describe_callee(right.child_by_field_name("function")))
        elif literal is not None:
            value = Assigned(False, CallShape(CALL_NAME, ()), literal)
        else:
            chain = dotted_chain(right)
            if chain is None:
                return
            value = Assigned(False, CallShape(CALL_ATTR if len(chain) > 1 else CALL_NAME, chain))
        self.r.assignments.setdefault(scope.id, {})[node_text(left)] = value

    def _record_annotation(self, node: Node, scope: _Scope) -> None:
        """Ghi kiểu của `x: T = ...` / `x: T`, và alias kiểu ở cấp module hoặc class
        (`ScopeDep = Annotated[RepoScope, ...]`, `X: TypeAlias = Foo | None`)."""
        left = node.child_by_field_name("left")
        if left is None or left.type != "identifier":
            return
        type_node = node.child_by_field_name("type")
        right = node.child_by_field_name("right")
        is_alias_decl = type_node is not None and unwrap_type_node(type_node) in (
            ("TypeAlias",), ("typing", "TypeAlias"))
        if type_node is not None and not is_alias_decl:
            chain = unwrap_type_node(type_node)
        elif scope.kind in ("module", "class") and (is_alias_decl or is_type_alias_value(right)):
            chain = unwrap_type_node(right)
        else:
            return
        if chain is not None:
            self.r.annotations.setdefault(scope.id, {})[node_text(left)] = chain

    def _assign(self, left: Node | None, scope: _Scope) -> None:
        if scope.kind == "function":
            scope.locals.update(target_names(left))

    def _import(self, node: Node, scope: _Scope) -> None:
        bindings = read_import(node, self.r.module_id, self.r.is_package)
        if scope.kind == "function":
            # `def f(): from c import helper`: không ghi đè `helper` import ở cấp file.
            self.r.scoped_imports.setdefault(scope.id, {}).update(bindings.names)
        else:
            self.r.imports.update(bindings.names)
        if bindings.star is not None:
            self.r.star_imports.append(bindings.star)
        self.r.imported_modules.extend(bindings.modules)


def extract(tree: Tree, rel_path: str, data: bytes) -> FileResult:
    module_id, is_package = module_id_for(rel_path)
    result = FileResult(rel_path=rel_path, module_id=module_id, is_package=is_package,
                        has_error=tree.root_node.has_error, lines=count_lines(data))
    _Extractor(result).run(tree.root_node)
    return result


def extract_source(source: str | bytes, rel_path: str = "mod.py") -> FileResult:
    """Tiện cho test: parse và trích xuất trực tiếp từ một chuỗi code."""
    data = source.encode("utf-8") if isinstance(source, str) else source
    return extract(new_parser().parse(data), rel_path, data)
