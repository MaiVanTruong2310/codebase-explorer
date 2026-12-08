"""Duyệt cây tree-sitter của một file Go thành `GoFile`.

Hình dạng cây được ghi ở `docs/design/go-plan.md` (kết quả giai đoạn 0). Vài điểm cần nhớ:

- Field nhúng là `field_declaration` không có field `name`.
- Trong interface, interface nhúng và ràng buộc kiểu đều là `type_elem`; chỉ `type_elem` có
  đúng một tên kiểu là nhúng.
- `F[int](x)` được parse thành `type_conversion_expression`, nên nó được giữ như lời gọi; resolver
  biết `F` là hàm hay kiểu.
- Lời gọi trong hàm literal thuộc về hàm có tên bao quanh nó.
"""

from __future__ import annotations

import re

import tree_sitter as ts

from .model import (
    E_ADDR,
    E_ASSERT,
    E_CALL,
    E_COMPOSITE,
    E_CONVERT,
    E_FUNC,
    E_INDEX,
    E_NAME,
    E_OTHER,
    E_RECV,
    E_SELECT,
    Binding,
    Expr,
    GoCall,
    GoFile,
    GoFunc,
    GoImport,
    GoRef,
    GoTypeDecl,
    GoVar,
    TChan,
    TFunc,
    TMap,
    TName,
    TSlice,
    TStruct,
    TypeExpr,
)

_OTHER = Expr(E_OTHER)
# Quy ước của `go generate` (https://go.dev/s/generatedcode): dòng này nằm trước `package`.
_GENERATED = re.compile(rb"^// Code generated .* DO NOT EDIT\.\r?$", re.MULTILINE)
# Ràng buộc build (https://pkg.go.dev/cmd/go#hdr-Build_constraints), cũng nằm trước `package`.
_BUILD = re.compile(rb"^//go:build[ \t]+([^\r\n]*)", re.MULTILINE)


def _text(node: ts.Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", "replace")


def _line(node: ts.Node) -> int:
    return node.start_point[0] + 1


def _end(node: ts.Node) -> int:
    return node.end_point[0] + 1


def parse_type(node: ts.Node | None) -> TypeExpr | None:
    """Kiểu từ một nút kiểu; None với struct/interface literal và kiểu không hỗ trợ."""
    if node is None:
        return None
    t = node.type
    if t == "type_identifier":
        return TName(None, _text(node))
    if t == "qualified_type":
        return TName(_text(node.child_by_field_name("package")),
                     _text(node.child_by_field_name("name")))
    if t in ("pointer_type", "parenthesized_type"):
        inner = node.named_children
        return parse_type(inner[0]) if inner else None
    if t == "generic_type":
        return parse_type(node.child_by_field_name("type"))
    if t in ("slice_type", "array_type", "implicit_length_array_type"):
        return TSlice(parse_type(node.child_by_field_name("element")))
    if t == "map_type":
        return TMap(parse_type(node.child_by_field_name("key")),
                    parse_type(node.child_by_field_name("value")))
    if t == "channel_type":
        return TChan(parse_type(node.child_by_field_name("value")))
    if t == "function_type":
        return TFunc(_results(node.child_by_field_name("result")))
    if t == "struct_type":
        return TStruct(tuple(_struct_fields(node)))
    if t == "type_elem":
        inner = node.named_children
        return parse_type(inner[0]) if len(inner) == 1 else None
    return None


def _struct_fields(node: ts.Node) -> list[tuple[str, TypeExpr | None]]:
    """(tên, kiểu) của các field trực tiếp của một `struct_type`; field nhúng mang tên kiểu."""
    out: list[tuple[str, TypeExpr | None]] = []
    for fd in _descendants(node, "field_declaration", stop=("struct_type",)):
        parsed = parse_type(fd.child_by_field_name("type"))
        names = fd.children_by_field_name("name")
        if not names:
            if isinstance(parsed, TName):
                out.append((parsed.name, parsed))
            continue
        out += [(_text(n), parsed) for n in names]
    return out


def _results(node: ts.Node | None) -> tuple[TypeExpr | None, ...]:
    """Kết quả của hàm: một kiểu, hoặc `parameter_list` (có tên hoặc không)."""
    if node is None:
        return ()
    if node.type != "parameter_list":
        return (parse_type(node),)
    return tuple(t for _, t in _params(node))


def _params(node: ts.Node | None) -> list[tuple[str, TypeExpr | None]]:
    """(tên, kiểu) của từng tham số; tham số không tên có tên rỗng. `...T` thành slice."""
    out: list[tuple[str, TypeExpr | None]] = []
    if node is None:
        return out
    for p in node.named_children:
        if p.type not in ("parameter_declaration", "variadic_parameter_declaration"):
            continue
        typ = parse_type(p.child_by_field_name("type"))
        if p.type == "variadic_parameter_declaration":
            typ = TSlice(typ)
        names = [_text(c) for c in p.children_by_field_name("name")]
        for name in names or [""]:
            out.append((name, typ))
    return out


def _type_params(node: ts.Node | None) -> frozenset[str]:
    if node is None:
        return frozenset()
    return frozenset(_text(n) for d in node.named_children
                     if d.type == "type_parameter_declaration"
                     for n in d.children_by_field_name("name"))


def _expr_type(node: ts.Node) -> TypeExpr | None:
    """Đối số kiểu của `new(T)`, `make(T)`: có thể là nút kiểu hoặc `identifier`/`selector`."""
    if node.type == "identifier":
        return TName(None, _text(node))
    if node.type == "selector_expression":
        operand = node.child_by_field_name("operand")
        if operand is not None and operand.type == "identifier":
            return TName(_text(operand), _text(node.child_by_field_name("field")))
        return None
    return parse_type(node)


def expr(node: ts.Node | None) -> Expr:
    if node is None:
        return _OTHER
    t = node.type
    if t == "identifier":
        return Expr(E_NAME, _text(node))
    if t == "selector_expression":
        return Expr(E_SELECT, _text(node.child_by_field_name("field")),
                    expr(node.child_by_field_name("operand")))
    if t == "call_expression":
        fn = node.child_by_field_name("function")
        args_node = node.child_by_field_name("arguments")
        args = [a for a in args_node.named_children if a.type != "comment"] if args_node else []
        typ = None
        if fn is not None and fn.type == "identifier" and _text(fn) in ("new", "make") and args:
            typ = _expr_type(args[0])
        return Expr(E_CALL, base=expr(fn), type=typ, args=tuple(expr(a) for a in args[:1]))
    if t == "type_conversion_expression":
        tnode = node.child_by_field_name("type")
        operand = expr(node.child_by_field_name("operand"))
        name = tnode
        if name is not None and name.type == "generic_type":
            name = name.child_by_field_name("type")
        if name is not None and name.type == "type_identifier":
            # `F[int](x)` hay `List[int](x)`: cú pháp không phân biệt được hàm với kiểu.
            return Expr(E_CALL, base=Expr(E_NAME, _text(name)), args=(operand,))
        if name is not None and name.type == "qualified_type":
            base = Expr(E_SELECT, _text(name.child_by_field_name("name")),
                        Expr(E_NAME, _text(name.child_by_field_name("package"))))
            return Expr(E_CALL, base=base, args=(operand,))
        return Expr(E_CONVERT, type=parse_type(tnode), args=(operand,))
    if t == "composite_literal":
        return Expr(E_COMPOSITE, type=parse_type(node.child_by_field_name("type")))
    if t == "unary_expression":
        op = _text(node.child_by_field_name("operator"))
        base = expr(node.child_by_field_name("operand"))
        if op in ("&", "*"):
            return Expr(E_ADDR, base=base)
        if op == "<-":
            return Expr(E_RECV, base=base)
        return _OTHER
    if t in ("parenthesized_expression",):
        inner = [c for c in node.named_children if c.type != "comment"]
        return Expr(E_ADDR, base=expr(inner[0])) if inner else _OTHER
    if t == "slice_expression":
        return Expr(E_ADDR, base=expr(node.child_by_field_name("operand")))
    if t == "index_expression":
        return Expr(E_INDEX, base=expr(node.child_by_field_name("operand")))
    if t == "type_assertion_expression":
        return Expr(E_ASSERT, base=expr(node.child_by_field_name("operand")),
                    type=parse_type(node.child_by_field_name("type")))
    if t == "func_literal":
        return Expr(E_FUNC, type=TFunc(_results(node.child_by_field_name("result"))))
    return _OTHER


def _exprs(node: ts.Node | None) -> list[ts.Node]:
    if node is None:
        return []
    if node.type == "expression_list":
        return [c for c in node.named_children if c.type != "comment"]
    return [node]


def _assign(names: list[str], values: list[ts.Node], typ: TypeExpr | None,
            decl: ts.Node | None, end: int) -> list[Binding]:
    """Binding cho `a, b := x, y`, `a, err := f()`, `var a T`, `var a, b = f()`. Tên có hiệu
    lực từ cuối câu khai báo `decl` (None: cấp package)."""
    out: list[Binding] = []
    line = col = vline = vcol = 0
    if decl is not None:
        line, col = decl.end_point[0] + 1, decl.end_point[1]
        vline, vcol = decl.start_point[0] + 1, decl.start_point[1]
    for i, name in enumerate(names):
        if name == "_":
            continue
        if len(values) == len(names):
            value, index = expr(values[i]), -1
        elif len(values) == 1:
            value, index = expr(values[0]), i
        else:
            value, index = None, -1
        out.append(Binding(name, line, end, typ, value, index, col=col, vline=vline,
                           vcol=vcol))
    return out


class _Extractor:
    def __init__(self, rel_path: str, root: ts.Node, data: bytes, is_test_file: bool) -> None:
        self.f = GoFile(rel_path, "", data.count(b"\n") + (0 if data.endswith(b"\n") else 1),
                        root.has_error, is_test_file)
        self.root = root
        self.data = data
        self.counts: dict[str, int] = {}

    def _qual(self, base: str) -> str:
        """Tên không trùng trong file: `init`, `init#2`... (cũng cho `_` và tên lặp lại)."""
        n = self.counts.get(base, 0) + 1
        self.counts[base] = n
        return base if n == 1 else f"{base}#{n}"

    def run(self) -> GoFile:
        for node in self.root.named_children:
            t = node.type
            if t == "package_clause":
                ident = next((c for c in node.named_children
                              if c.type == "package_identifier"), None)
                self.f.package = _text(ident)
            elif t == "import_declaration":
                self._imports(node)
            elif t == "function_declaration":
                self._func(node, None)
            elif t == "method_declaration":
                self._func(node, node.child_by_field_name("receiver"))
            elif t == "type_declaration":
                for spec in node.named_children:
                    if spec.type in ("type_spec", "type_alias"):
                        self._type(spec)
            elif t in ("var_declaration", "const_declaration"):
                self._package_vars(node)
        package = next((n for n in self.root.named_children if n.type == "package_clause"),
                       None)
        if package is not None:
            header = self.data[:package.start_byte]
            self.f.generated = bool(_GENERATED.search(header))
            build = _BUILD.search(header)
            if build is not None:
                self.f.build = build.group(1).decode("utf-8", "replace").strip()
        self._type_refs(self.root)
        return self.f

    def _imports(self, node: ts.Node) -> None:
        for spec in _descendants(node, "import_spec"):
            path = _text(spec.child_by_field_name("path")).strip('"`')
            name = spec.child_by_field_name("name")
            self.f.imports.append(GoImport(path, _text(name) if name is not None else None,
                                           _line(spec)))

    # --- khai báo ---------------------------------------------------------------------------

    def _func(self, node: ts.Node, receiver: ts.Node | None) -> None:
        name = _text(node.child_by_field_name("name"))
        recv_type = recv_name = None
        tparams = _type_params(node.child_by_field_name("type_parameters"))
        bindings: list[Binding] = []
        line, end = _line(node), _end(node)
        if receiver is not None:
            decl = next((c for c in receiver.named_children
                         if c.type == "parameter_declaration"), None)
            if decl is not None:
                tnode = decl.child_by_field_name("type")
                while tnode is not None and tnode.type in ("pointer_type", "parenthesized_type"):
                    tnode = tnode.named_children[0] if tnode.named_children else None
                if tnode is not None and tnode.type == "generic_type":
                    args = tnode.child_by_field_name("type_arguments")
                    tparams |= frozenset(_text(a) for a in (args.named_children if args else []))
                    tnode = tnode.child_by_field_name("type")
                recv_type = _text(tnode) if tnode is not None else None
                rn = decl.child_by_field_name("name")
                recv_name = _text(rn) if rn is not None else None
                if recv_name and recv_type:
                    bindings.append(Binding(recv_name, line, end, TName(None, recv_type)))
        params = _params(node.child_by_field_name("parameters"))
        results_node = node.child_by_field_name("result")
        bindings += [Binding(n, line, end, t) for n, t in params if n and n != "_"]
        if results_node is not None and results_node.type == "parameter_list":
            bindings += [Binding(n, line, end, t) for n, t in _params(results_node)
                         if n and n != "_"]
        base = f"{recv_type}.{name}" if recv_type else name
        fn = GoFunc(name, self._qual(base), line, end, recv_type, recv_name, params,
                    _results(results_node), tparams, bindings)
        self.f.funcs.append(fn)
        body = node.child_by_field_name("body")
        if body is not None:
            self._body(body, fn)

    def _type(self, spec: ts.Node) -> None:
        name = _text(spec.child_by_field_name("name"))
        tnode = spec.child_by_field_name("type")
        decl = GoTypeDecl(name, _line(spec), _end(spec), "other")
        if spec.type == "type_alias":
            decl.kind = "alias"
            decl.underlying = parse_type(tnode)
        elif tnode is not None and tnode.type == "struct_type":
            decl.kind = "struct"
            for fd in _descendants(tnode, "field_declaration", stop=("struct_type",)):
                parsed = parse_type(fd.child_by_field_name("type"))
                if not fd.children_by_field_name("name") and isinstance(parsed, TName):
                    decl.embeds.append(parsed)
            decl.fields = _struct_fields(tnode)
        elif tnode is not None and tnode.type == "interface_type":
            decl.kind = "interface"
            for child in tnode.named_children:
                if child.type == "method_elem":
                    mname = _text(child.child_by_field_name("name"))
                    decl.methods.append(GoFunc(
                        mname, f"{name}.{mname}", _line(child), _end(child), name,
                        params=_params(child.child_by_field_name("parameters")),
                        results=_results(child.child_by_field_name("result")), abstract=True))
                elif child.type == "type_elem":
                    parsed = parse_type(child)
                    if isinstance(parsed, TName):
                        decl.embeds.append(parsed)
        else:
            decl.underlying = parse_type(tnode)
        self.f.types.append(decl)

    def _package_vars(self, node: ts.Node) -> None:
        for spec in _descendants(node, "var_spec", "const_spec", stop=("func_literal",)):
            names = [_text(n) for n in spec.children_by_field_name("name")]
            typ = parse_type(spec.child_by_field_name("type"))
            value_list = spec.child_by_field_name("value")
            values = _exprs(value_list)
            if value_list is not None:
                self._value_refs(value_list, None)
            for b in _assign(names, values, typ, None, 0):
                self.f.vars.append(GoVar(b.name, b.type, b.value, b.index))
            if len(names) == len(values):
                for name, value in zip(names, values, strict=True):
                    if value.type == "func_literal" and name != "_":
                        self._literal_func(name, value)
                        continue
                    self._calls_only(value)
            else:
                for value in values:
                    self._calls_only(value)

    def _literal_func(self, name: str, node: ts.Node) -> None:
        """`var h = func(...) {...}` cấp package thành một hàm tên `h`."""
        line, end = _line(node), _end(node)
        params = _params(node.child_by_field_name("parameters"))
        fn = GoFunc(name, self._qual(name), line, end, params=params,
                    results=_results(node.child_by_field_name("result")),
                    bindings=[Binding(n, line, end, t) for n, t in params if n and n != "_"])
        self.f.funcs.append(fn)
        body = node.child_by_field_name("body")
        if body is not None:
            self._body(body, fn)

    def _calls_only(self, node: ts.Node) -> None:
        """Lời gọi trong giá trị khởi tạo cấp package (thuộc về file)."""
        holder = GoFunc("", "", 0, 0)
        self._body(node, holder, in_func=False)

    # --- thân hàm ---------------------------------------------------------------------------

    def _body(self, node: ts.Node, fn: GoFunc, in_func: bool = True) -> None:
        owner = fn.qualname if in_func else None
        stack = [node]
        while stack:
            n = stack.pop()
            t = n.type
            if t == "call_expression" or (t == "type_conversion_expression"
                                          and _is_name_conversion(n)):
                callee = expr(n).base
                if callee is not None:
                    self.f.calls.append(GoCall(owner, _line(n), callee, n.start_point[1]))
            elif t == "short_var_declaration":
                names = [_text(c) for c in _exprs(n.child_by_field_name("left"))]
                values = _exprs(n.child_by_field_name("right"))
                fn.bindings += _assign(names, values, None, n, _scope_end(n))
            elif t == "var_spec":
                names = [_text(c) for c in n.children_by_field_name("name")]
                values = _exprs(n.child_by_field_name("value"))
                typ = parse_type(n.child_by_field_name("type"))
                fn.bindings += _assign(names, values, typ, n, _scope_end(n))
            elif t == "range_clause":
                left = n.child_by_field_name("left")
                right = expr(n.child_by_field_name("right"))
                end = _end(n.parent) if n.parent is not None else _end(n)
                for i, c in enumerate(_exprs(left)):
                    if c.type == "identifier" and _text(c) != "_":
                        fn.bindings.append(Binding(
                            _text(c), n.end_point[0] + 1, end, value=right, index=i,
                            range=True, col=n.end_point[1], vline=_line(n),
                            vcol=n.start_point[1]))
            elif t == "type_switch_statement":
                alias = _exprs(n.child_by_field_name("alias"))
                value = expr(n.child_by_field_name("value"))
                if len(alias) == 1:
                    name = _text(alias[0])
                    for case in n.named_children:
                        if case.type != "type_case":
                            continue
                        types = case.children_by_field_name("type")
                        typ = parse_type(types[0]) if len(types) == 1 else None
                        if typ is not None:
                            fn.bindings.append(Binding(name, _line(case), _end(case), typ))
                        else:
                            fn.bindings.append(Binding(name, _line(case), _end(case),
                                                       value=value))
            if t in ("argument_list", "expression_list", "literal_value", "send_statement"):
                self._value_refs(n, owner)
            if t == "func_literal":
                line, end = _line(n), _end(n)
                fn.bindings += [Binding(p, line, end, typ) for p, typ in
                                _params(n.child_by_field_name("parameters")) if p and p != "_"]
            # Nút lá (tên, literal) không chứa gì cần duyệt: bỏ để giảm số nút Python phải xử lý.
            stack.extend([c for c in reversed(n.named_children) if c.named_child_count])

    def _value_refs(self, node: ts.Node, owner: str | None) -> None:
        """Tên hoặc `x.y` đứng ở vị trí giá trị: có thể là hàm hay method dùng như giá trị."""
        if node.type == "expression_list":
            parent = node.parent
            if parent is None or _field_of(parent, node) == "left":
                return
            values = list(node.named_children)
        elif node.type in ("identifier", "selector_expression"):
            values = [node]  # `var h = f`: giá trị là một tên, không bọc trong expression_list
        elif node.type == "send_statement":
            value = node.child_by_field_name("value")
            values = [value] if value is not None else []
        elif node.type == "literal_value":
            values = []
            for el in node.named_children:
                if el.type == "keyed_element" and el.named_children:
                    el = el.named_children[-1]
                if el.type == "literal_element" and el.named_children:
                    el = el.named_children[0]
                values.append(el)
        else:
            values = list(node.named_children)
        for v in values:
            while v.type == "parenthesized_expression" and v.named_children:
                v = v.named_children[0]
            if v.type in ("identifier", "selector_expression"):
                self.f.refs.append(GoRef(owner, _line(v), v.start_point[1], expr(v)))

    def _type_refs(self, node: ts.Node) -> None:
        # Query chạy trong tree-sitter (C): duyệt cả cây bằng Python chậm gấp nhiều lần trên
        # repo lớn (đo trên terraform, xem go-plan.md).
        for _, caps in ts.QueryCursor(_qualified_types()).matches(node):
            pkg, name = _text(caps["p"][0]), _text(caps["n"][0])
            if pkg and name:
                self.f.type_refs.append(TName(pkg, name))


_QUALIFIED: list[ts.Query] = []


def _qualified_types() -> ts.Query:
    if not _QUALIFIED:
        import tree_sitter_go

        _QUALIFIED.append(ts.Query(
            ts.Language(tree_sitter_go.language()),
            "(qualified_type package: (package_identifier) @p name: (type_identifier) @n)"))
    return _QUALIFIED[0]


def _field_of(parent: ts.Node, child: ts.Node) -> str | None:
    for i, c in enumerate(parent.children):
        if c.id == child.id:
            return parent.field_name_for_child(i)
    return None


def _is_name_conversion(node: ts.Node) -> bool:
    """`F[int](x)` và `pkg.F[int](x)`: có thể là lời gọi hàm generic, không chắc là ép kiểu."""
    t = node.child_by_field_name("type")
    if t is None or t.type != "generic_type":
        return False
    inner = t.child_by_field_name("type")
    return inner is not None and inner.type in ("type_identifier", "qualified_type")


# Nút mở phạm vi mới cho tên khai báo bên trong nó.
_SCOPES = frozenset({
    "block", "if_statement", "for_statement", "expression_switch_statement",
    "type_switch_statement", "select_statement", "communication_case", "expression_case",
    "type_case", "default_case", "func_literal", "function_declaration", "method_declaration",
    "source_file"})


def _scope_end(node: ts.Node) -> int:
    """Dòng cuối của phạm vi chứa khai báo (khối, `if`, `for`, `case` gần nhất)."""
    parent = node.parent
    while parent is not None and parent.type not in _SCOPES:
        parent = parent.parent
    return _end(parent) if parent is not None else _end(node)


def _descendants(node: ts.Node, *types: str, stop: tuple[str, ...] = ()) -> list[ts.Node]:
    """Nút con cháu có loại trong `types`, theo thứ tự trong file. Không đi vào nút loại `stop`
    (trừ chính `node`)."""
    out: list[ts.Node] = []
    stack = list(reversed(node.named_children))
    while stack:
        n = stack.pop()
        if n.type in types:
            out.append(n)
        if n.type in stop:
            continue
        stack.extend(reversed(n.named_children))
    return out


def extract(rel_path: str, root: ts.Node, data: bytes, is_test_file: bool) -> GoFile:
    return _Extractor(rel_path, root, data, is_test_file).run()
