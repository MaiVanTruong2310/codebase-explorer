"""Trích xuất type, method, lời gọi và import từ cây tree-sitter của một file Java.

Quy tắc (xem plan đa ngôn ngữ, mục 3.3):
- Lời gọi trong lambda, class ẩn danh và class cục bộ (khai báo trong thân method) được tính
  cho method bao quanh; class ẩn danh và class cục bộ không thành node.
- Lời gọi trong khởi tạo field, khối `static {}` và khối khởi tạo được tính cho type.
- Biến cục bộ không theo khối: cùng tên khai báo hai lần với hai kiểu khác nhau thì coi như
  không biết kiểu.
"""

from __future__ import annotations

import re

import tree_sitter as ts

from .model import (
    CALL,
    CONSTRUCTOR_CALL,
    CONSTRUCTOR_NAME,
    FIELD,
    METHOD_CALL,
    NAME,
    NEW,
    OTHER,
    SUPER,
    SUPER_CONSTRUCTOR,
    THIS,
    THIS_CONSTRUCTOR,
    TYPED,
    Expr,
    JavaCall,
    JavaFile,
    JavaMethod,
    JavaRef,
    JavaType,
    Local,
)

_TYPE_DECLS = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "record",
    "annotation_type_declaration": "annotation",
}
_COMMENTS = frozenset({"line_comment", "block_comment"})
_GENERIC_ARGS = re.compile(r"<[^<>]*>")
ANNOTATION = "annotation"
ASSIGNED = "assigned"


def _text(node: ts.Node | None, data: bytes) -> str:
    if node is None:
        return ""
    return data[node.start_byte:node.end_byte].decode("utf-8", "replace")


def erase(type_text: str) -> str:
    """Bỏ generic, annotation và khoảng trắng: `java.util.List<String>` -> `java.util.List`,
    `Map.Entry<K, V>[]` -> `Map.Entry[]`."""
    text = re.sub(r"@[\w.]+(\([^)]*\))?\s*", "", type_text)
    while True:
        stripped = _GENERIC_ARGS.sub("", text)
        if stripped == text:
            break
        text = stripped
    return re.sub(r"\s+", "", text)


def type_arguments(type_text: str) -> tuple[str, ...]:
    """Tham số generic cấp đầu, đã `erase`: `Map<String, List<Pet>>` -> ("String", "List").
    `? extends Foo` và `? super Foo` -> "Foo"; `?` -> "". Kiểu không có generic -> ()."""
    text = re.sub(r"@[\w.]+(\([^)]*\))?\s*", "", type_text)
    start = text.find("<")
    if start < 0:
        return ()
    depth = 0
    parts: list[str] = []
    current: list[str] = []
    for ch in text[start + 1:]:
        if ch == "<":
            depth += 1
        elif ch == ">":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(ch)
    parts.append("".join(current))
    out = []
    for p in parts:
        p = p.strip()
        p = re.sub(r"^\?\s*(extends|super)\s+", "", p)
        out.append("" if p == "?" else erase(p))
    return tuple(out)


def short_type(type_text: str) -> str:
    """Kiểu dùng trong chữ ký method: bỏ tên package, `java.util.List[]` -> `List[]`."""
    erased = erase(type_text)
    base, sep, dims = erased.partition("[")
    return base.rsplit(".", 1)[-1] + (sep + dims if sep else "")


def _arg_nodes(args: ts.Node | None) -> list[ts.Node]:
    if args is None:
        return []
    return [c for c in args.named_children if c.type not in _COMMENTS]


def _argc(args: ts.Node | None) -> int:
    return len(_arg_nodes(args))


# Kiểu của literal, dùng để chọn overload.
_LITERAL_TYPES = {
    "decimal_integer_literal": "int", "hex_integer_literal": "int",
    "octal_integer_literal": "int", "binary_integer_literal": "int",
    "decimal_floating_point_literal": "double", "hex_floating_point_literal": "double",
    "true": "boolean", "false": "boolean", "character_literal": "char", "null_literal": "null",
    "string_literal": "String", "text_block": "String", "class_literal": "Class",
}


def _annotations(node: ts.Node, data: bytes) -> list[str]:
    """Tên annotation trong `modifiers`, không kèm `@` và đối số: `RestController`,
    `org.junit.Test`."""
    out: list[str] = []
    for child in node.children:
        if child.type != "modifiers":
            continue
        for mod in child.named_children:
            if mod.type in ("marker_annotation", "annotation"):
                out.append(_text(mod.child_by_field_name("name"), data))
    return out


def _has_modifier(node: ts.Node, word: str) -> bool:
    for child in node.children:
        if child.type == "modifiers":
            return any(m.type == word for m in child.children)
    return False


def _dims(node: ts.Node, data: bytes) -> str:
    """Phần `[]` đặt sau tên (`String x[]`, `int a[][]`), chuẩn hoá thành "[]" mỗi chiều."""
    dims = node.child_by_field_name("dimensions")
    return "[]" * _text(dims, data).count("[") if dims is not None else ""


class _Extractor:
    def __init__(self, rel_path: str, data: bytes, root: ts.Node) -> None:
        self.data = data
        self.out = JavaFile(rel_path=rel_path, package="", lines=_count_lines(data),
                            has_error=root.has_error)
        # Đang duyệt khối khởi tạo `static {}` / `{}` (xem `JavaCall.init_block`).
        self._init_block = False

    # --- cấp file ---

    def run(self, root: ts.Node) -> JavaFile:
        for child in root.named_children:
            if child.type == "package_declaration":
                name = next((c for c in child.named_children
                             if c.type in ("scoped_identifier", "identifier")), None)
                self.out.package = _text(name, self.data)
            elif child.type == "import_declaration":
                self._import(child)
            elif child.type in _TYPE_DECLS:
                self._type(child, None, frozenset())
        return self.out

    def _import(self, node: ts.Node) -> None:
        name = next((c for c in node.named_children
                     if c.type in ("scoped_identifier", "identifier")), None)
        if name is None:
            return
        full = _text(name, self.data)
        is_static = any(c.type == "static" for c in node.children)
        is_star = any(c.type == "asterisk" for c in node.children)
        if is_static and is_star:
            self.out.static_star_imports.append(full)
        elif is_static:
            owner, _, member = full.rpartition(".")
            if owner:
                self.out.static_imports[member] = owner
        elif is_star:
            self.out.star_imports.append(full)
        else:
            self.out.imports[full.rsplit(".", 1)[-1]] = full

    # --- type ---

    def _type(self, node: ts.Node, outer: str | None, outer_params: frozenset[str]) -> None:
        name = _text(node.child_by_field_name("name"), self.data)
        if not name:
            return
        qualname = f"{outer}.{name}" if outer else name
        type_params = outer_params | self._type_params(node)
        jt = JavaType(qualname=qualname, name=name, kind=_TYPE_DECLS[node.type],
                      line=node.start_point[0] + 1, end_line=node.end_point[0] + 1,
                      outer=outer, annotations=_annotations(node, self.data),
                      type_params=type_params)
        # Bỏ comment xen giữa (`extends /* note */ Base`): nó cũng là con có tên của mệnh đề.
        superclass = node.child_by_field_name("superclass")
        sups = [c for c in superclass.named_children
                if c.type not in _COMMENTS] if superclass is not None else []
        if sups:
            sup = sups[0]
            jt.superclass = erase(_text(sup, self.data))
            jt.super_args[jt.superclass] = self._args(sup, type_params)
        for child in node.children:
            if child.type in ("super_interfaces", "extends_interfaces"):
                for lst in child.named_children:
                    if lst.type in _COMMENTS:
                        continue
                    for t in lst.named_children:
                        if t.type in _COMMENTS:
                            continue
                        iface = erase(_text(t, self.data))
                        jt.interfaces.append(iface)
                        jt.super_args[iface] = self._args(t, type_params)
        if node.type == "record_declaration":
            params = node.child_by_field_name("parameters")
            for p in params.named_children if params is not None else []:
                pname = _text(p.child_by_field_name("name"), self.data)
                if pname:
                    jt.record_components.append(pname)
                    local = self._local(p.child_by_field_name("type"), type_params)
                    jt.fields[pname] = local.type
                    jt.field_args[pname] = local.args
        self.out.types.append(jt)
        body = node.child_by_field_name("body")
        if body is not None:
            self._type_body(body, jt)

    def _type_params(self, node: ts.Node) -> frozenset[str]:
        params = node.child_by_field_name("type_parameters")
        if params is None:
            return frozenset()
        names = set()
        for p in params.named_children:
            ident = next((c for c in p.named_children if c.type in ("type_identifier",
                                                                    "identifier")), None)
            if ident is not None:
                names.add(_text(ident, self.data))
        return frozenset(names)

    def _type_body(self, body: ts.Node, jt: JavaType) -> None:
        for member in body.named_children:
            kind = member.type
            if kind in _TYPE_DECLS:
                self._type(member, jt.qualname, jt.type_params)
            elif kind in ("method_declaration", "constructor_declaration",
                          "compact_constructor_declaration"):
                self._method(member, jt)
            elif kind in ("field_declaration", "constant_declaration"):
                flocal = self._local(member.child_by_field_name("type"), jt.type_params)
                for decl in member.children_by_field_name("declarator"):
                    fname = _text(decl.child_by_field_name("name"), self.data)
                    if fname:
                        dlocal = self._with_dims(flocal, decl)
                        jt.fields[fname] = dlocal.type
                        jt.field_args[fname] = dlocal.args
                    self._walk(decl.child_by_field_name("value"), jt.qualname, {})
            elif kind in ("static_initializer", "block"):
                self._init_block = True
                try:
                    self._walk(member, jt.qualname, jt.init_locals, jt.type_params)
                finally:
                    self._init_block = False
            elif kind == "enum_body_declarations":
                self._type_body(member, jt)
            elif kind == "enum_constant":
                # Hằng enum là field tĩnh có kiểu là chính enum: `Color.RED.toHex()`.
                cname = _text(member.child_by_field_name("name"), self.data)
                if cname:
                    jt.fields[cname] = jt.name
                    jt.field_args[cname] = ()
                # Thân riêng của hằng enum giống class ẩn danh: tính cho type enum.
                self._walk(member.child_by_field_name("arguments"), jt.qualname, {})
                self._walk(member.child_by_field_name("body"), jt.qualname, {})

    def _local_type(self, type_node: ts.Node | None, type_params: frozenset[str]) -> str | None:
        if type_node is None:
            return None
        t = erase(_text(type_node, self.data))
        if not t or t == "var" or t.split("[", 1)[0] in type_params:
            return None
        return t

    def _args(self, type_node: ts.Node | None, type_params: frozenset[str]) -> tuple[str, ...]:
        """Tham số generic của kiểu; tham số là type parameter (`T`) thành "" (không biết)."""
        if type_node is None:
            return ()
        return tuple("" if a.split("[", 1)[0] in type_params else a
                     for a in type_arguments(_text(type_node, self.data)))

    def _local(self, type_node: ts.Node | None, type_params: frozenset[str],
               via: str = ANNOTATION) -> Local:
        t = self._local_type(type_node, type_params)
        return Local(t, via, self._args(type_node, type_params) if t else ())

    def _with_dims(self, local: Local, decl: ts.Node) -> Local:
        """Kiểu của tên khai báo kiểu C (`Foo arr[]`): kiểu khai báo cộng phần `[]` của tên."""
        dims = _dims(decl, self.data)
        if not dims or local.type is None:
            return local
        return Local(local.type + dims, local.via)

    # --- method ---

    def _method(self, node: ts.Node, jt: JavaType) -> None:
        is_ctor = node.type != "method_declaration"
        name = CONSTRUCTOR_NAME if is_ctor else _text(node.child_by_field_name("name"),
                                                      self.data)
        if not name:
            return
        type_params = jt.type_params | self._type_params(node)
        method = JavaMethod(qualname="", name=name, owner=jt.qualname,
                            line=node.start_point[0] + 1, end_line=node.end_point[0] + 1,
                            is_constructor=is_ctor,
                            is_static=_has_modifier(node, "static"),
                            is_private=_has_modifier(node, "private"),
                            annotations=_annotations(node, self.data),
                            type_params=type_params)
        if node.type == "compact_constructor_declaration":
            # Constructor rút gọn của record nhận đúng các thành phần của record.
            method.params = [short_type(jt.fields[c] or "Object") for c in jt.record_components]
            for c in jt.record_components:
                method.locals[c] = Local(jt.fields[c], ANNOTATION, jt.field_args.get(c, ()))
        params = node.child_by_field_name("parameters")
        for p in params.named_children if params is not None else []:
            if p.type == "formal_parameter":
                ptype = p.child_by_field_name("type")
                pname = _text(p.child_by_field_name("name"), self.data)
                # `String x[]` là `String[] x`: phần `[]` nằm ở con `dimensions`, không ở `type`.
                method.params.append(short_type(_text(ptype, self.data)) + _dims(p, self.data))
            elif p.type == "spread_parameter":
                ptype = next((c for c in p.named_children if c.type not in (
                    "variable_declarator", "modifiers")), None)
                decl = next((c for c in p.named_children if c.type == "variable_declarator"),
                            None)
                pname = _text(decl.child_by_field_name("name") if decl else None, self.data)
                method.params.append(short_type(_text(ptype, self.data)) + "...")
                method.varargs = True
                # Trong thân method, tham số varargs là một mảng.
                ptype_text = self._local_type(ptype, type_params)
                if pname:
                    method.locals[pname] = Local(f"{ptype_text}[]" if ptype_text else None,
                                                 ANNOTATION)
                continue
            else:
                continue
            if pname:
                method.locals[pname] = self._with_dims(self._local(ptype, type_params), p)
        if not is_ctor:
            ret = self._local(node.child_by_field_name("type"), type_params)
            method.return_type, method.return_args = ret.type, ret.args
        method.qualname = f"{jt.qualname}.{name}({','.join(method.params)})"
        self.out.methods.append(method)
        self._walk(node.child_by_field_name("body"), method.qualname, method.locals,
                   type_params)

    # --- thân method: lời gọi, biến cục bộ ---

    def _declare(self, locals_: dict[str, Local], name: str, local: Local) -> None:
        if not name:
            return
        old = locals_.get(name)
        if old is not None and old.type != local.type:
            locals_[name] = Local(None, ANNOTATION)
        else:
            locals_[name] = local

    def _walk(self, node: ts.Node | None, scope: str, locals_: dict[str, Local],
              type_params: frozenset[str] = frozenset()) -> None:
        """Duyệt bằng ngăn xếp (không đệ quy) để file sâu không làm tràn stack."""
        if node is None:
            return
        # Mỗi phần tử: (node, kiểu của class ẩn danh gần nhất bao quanh node, nếu có).
        stack: list[tuple[ts.Node, str | None]] = [(node, None)]
        while stack:
            n, anonymous = stack.pop()
            kind = n.type
            if kind == "local_variable_declaration":
                self._local_declaration(n, locals_, type_params)
            elif kind in ("enhanced_for_statement", "resource"):
                name = _text(n.child_by_field_name("name"), self.data)
                self._declare(locals_, name,
                              self._local(n.child_by_field_name("type"), type_params))
            elif kind == "catch_formal_parameter":
                catch_type = next((c for c in n.named_children if c.type == "catch_type"), None)
                types = catch_type.named_children if catch_type is not None else []
                ctype = (self._local_type(types[0], type_params) if len(types) == 1 else None)
                self._declare(locals_, _text(n.child_by_field_name("name"), self.data),
                              Local(ctype, ANNOTATION))
            elif kind == "instanceof_expression":
                pname = _text(n.child_by_field_name("name"), self.data)
                if pname:
                    self._declare(locals_, pname, Local(
                        self._local_type(n.child_by_field_name("right"), type_params),
                        ANNOTATION))
            elif kind == "lambda_expression":
                self._lambda_params(n.child_by_field_name("parameters"), locals_)
            elif kind == "method_invocation":
                obj = n.child_by_field_name("object")
                args = _arg_nodes(n.child_by_field_name("arguments"))
                self.out.calls.append(JavaCall(
                    scope, n.start_point[0] + 1, METHOD_CALL,
                    _text(n.child_by_field_name("name"), self.data),
                    self._expr(obj) if obj is not None else None,
                    len(args), tuple(self._expr(a) for a in args), anonymous,
                    self._init_block))
            elif kind == "object_creation_expression":
                tname = erase(_text(n.child_by_field_name("type"), self.data))
                args = _arg_nodes(n.child_by_field_name("arguments"))
                self.out.calls.append(JavaCall(
                    scope, n.start_point[0] + 1, CONSTRUCTOR_CALL, tname, None,
                    len(args), tuple(self._expr(a) for a in args), anonymous,
                    self._init_block))
                stack.extend((c, tname if c.type == "class_body" else anonymous)
                             for c in reversed(n.named_children))
                continue
            elif kind == "explicit_constructor_invocation":
                ctor = n.child_by_field_name("constructor")
                if ctor is not None and n.child_by_field_name("object") is None:
                    call_kind = THIS_CONSTRUCTOR if ctor.type == "this" else SUPER_CONSTRUCTOR
                    args = _arg_nodes(n.child_by_field_name("arguments"))
                    self.out.calls.append(JavaCall(
                        scope, n.start_point[0] + 1, call_kind, CONSTRUCTOR_NAME, None,
                        len(args), tuple(self._expr(a) for a in args),
                        init_block=self._init_block))
            elif kind == "method_reference":
                self._method_reference(n, scope)
            elif kind in ("formal_parameter", "spread_parameter"):
                # Tham số của method trong class ẩn danh hoặc class cục bộ.
                pname = _text(n.child_by_field_name("name"), self.data)
                if pname:
                    self._declare(locals_, pname, self._with_dims(
                        self._local(n.child_by_field_name("type"), type_params), n))
            stack.extend((c, anonymous) for c in reversed(n.named_children))

    def _local_declaration(self, n: ts.Node, locals_: dict[str, Local],
                           type_params: frozenset[str]) -> None:
        type_node = n.child_by_field_name("type")
        declared = self._local(type_node, type_params)
        is_var = _text(type_node, self.data) == "var"
        for decl in n.children_by_field_name("declarator"):
            name = _text(decl.child_by_field_name("name"), self.data)
            value = decl.child_by_field_name("value")
            if is_var:
                if (value is not None and value.type == "object_creation_expression"
                        and not any(c.type == "class_body" for c in value.named_children)):
                    vtype_node = value.child_by_field_name("type")
                    vtype = erase(_text(vtype_node, self.data))
                    self._declare(locals_, name, Local(vtype or None, ASSIGNED,
                                                       self._args(vtype_node, type_params)))
                else:
                    self._declare(locals_, name, Local(None, ASSIGNED))
            else:
                self._declare(locals_, name, self._with_dims(declared, decl))

    def _lambda_params(self, params: ts.Node | None, locals_: dict[str, Local]) -> None:
        if params is None:
            return
        if params.type == "identifier":
            self._declare(locals_, _text(params, self.data), Local(None, ANNOTATION))
            return
        for p in params.named_children:
            if p.type == "identifier":
                self._declare(locals_, _text(p, self.data), Local(None, ANNOTATION))
            # formal_parameter có kiểu được xử lý khi duyệt tới nó.

    def _method_reference(self, n: ts.Node, scope: str) -> None:
        children = n.named_children
        if not children:
            return
        if n.children[-1].type == "new":
            # `Foo::new`: tham chiếu tới constructor của Foo.
            self.out.refs.append(JavaRef(scope, n.start_point[0] + 1,
                                         Expr(TYPED, erase(_text(children[0], self.data))),
                                         CONSTRUCTOR_NAME, self._init_block))
            return
        target, last = children[0], children[-1]
        if len(children) < 2 or last.type != "identifier":
            return
        self.out.refs.append(JavaRef(scope, n.start_point[0] + 1, self._expr(target),
                                     _text(last, self.data), self._init_block))

    def _expr(self, n: ts.Node) -> Expr:
        kind = n.type
        if kind == "this":
            return Expr(THIS)
        if kind == "super":
            return Expr(SUPER)
        if kind in ("identifier", "type_identifier"):
            return Expr(NAME, _text(n, self.data))
        if kind in ("scoped_identifier", "scoped_type_identifier"):
            parts = [p for p in re.split(r"\s*\.\s*", _text(n, self.data)) if p]
            if not parts:  # nút rỗng khi file có lỗi cú pháp
                return Expr(OTHER)
            expr = Expr(NAME, parts[0])
            for part in parts[1:]:
                expr = Expr(FIELD, part, expr)
            return expr
        if kind == "field_access":
            obj = n.child_by_field_name("object")
            return Expr(FIELD, _text(n.child_by_field_name("field"), self.data),
                        self._expr(obj) if obj is not None else Expr(OTHER))
        if kind == "object_creation_expression":
            if any(c.type == "class_body" for c in n.named_children):
                return Expr(OTHER)
            return Expr(NEW, erase(_text(n.child_by_field_name("type"), self.data)))
        if kind == "method_invocation":
            obj = n.child_by_field_name("object")
            args = _arg_nodes(n.child_by_field_name("arguments"))
            return Expr(CALL, _text(n.child_by_field_name("name"), self.data),
                        self._expr(obj) if obj is not None else None,
                        len(args), tuple(self._expr(a) for a in args))
        if kind == "parenthesized_expression" and n.named_children:
            return self._expr(n.named_children[0])
        if kind == "cast_expression":
            return Expr(TYPED, erase(_text(n.child_by_field_name("type"), self.data)))
        if kind in _LITERAL_TYPES:
            literal = _LITERAL_TYPES[kind]
            text = _text(n, self.data)
            if kind == "decimal_integer_literal" and text[-1:] in ("l", "L"):
                literal = "long"
            elif kind == "decimal_floating_point_literal" and text[-1:] in ("f", "F"):
                literal = "float"
            return Expr(TYPED, literal)
        return Expr(OTHER)


def _count_lines(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def extract(tree: ts.Tree, rel_path: str, data: bytes) -> JavaFile:
    return _Extractor(rel_path, data, tree.root_node).run(tree.root_node)
