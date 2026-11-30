"""Duyệt cây tree-sitter của một file TS/JS và trích ra định nghĩa, lời gọi, import, export.

Phạm vi tên (binding) được tính ngay ở đây: mỗi hàm là một frame chứa tên định nghĩa (hàm,
class) và tên giá trị (biến, tham số). Sau khi duyệt hết file mới gắn binding cho lời gọi, vì
JS cho phép gọi hàm khai báo phía dưới (hoisting). Khối `{ }`, `if`, `for` không tạo frame
riêng: `let/const` trong khối được tính cho cả hàm, nên tên che nhau giữa hai khối có thể sai.

Ý tưởng đặt tên arrow function theo `variable_declarator` lấy từ codebase-memory-mcp
(`extract_defs.c`, xem `docs/reference-codebase-memory-mcp.md`); cách duyệt và mô hình dữ liệu
là của dự án này.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

import tree_sitter as ts

from .model import (
    B_DEF,
    B_FREE,
    B_IMPORT,
    B_LOCAL,
    B_NONE,
    B_SUPER,
    B_THIS,
    CALL,
    DEFAULT,
    DYNAMIC,
    F_CLASS,
    F_ENUM,
    F_FUNCTION,
    F_HOOK,
    F_INTERFACE,
    F_METHOD,
    F_NAMESPACE,
    F_TEST,
    JSX,
    NAMESPACE,
    NEW,
    REF,
    REQUIRE,
    SIDE_EFFECT,
    STATIC,
    SUPER_CALL,
    VIA_ANNOTATION,
    VIA_ASSIGNED,
    TsCall,
    TsDef,
    TsExport,
    TsFile,
    TsImport,
)
from .tests import DESCRIBE, HOOK, TEST, TestCall, classify, literal_string

_FUNCTIONS = frozenset({"arrow_function", "function_expression", "function",
                        "generator_function"})
_FUNCTION_DECLS = frozenset({"function_declaration", "generator_function_declaration"})
_CLASS_DECLS = frozenset({"class_declaration", "abstract_class_declaration"})
# Khai báo không có thân chạy được: bỏ qua cả cây con.
_SKIP = frozenset({"type_alias_declaration", "function_signature", "ambient_declaration",
                   "abstract_method_signature", "method_signature", "index_signature",
                   "comment", "jsx_closing_element", "import_alias"})
# Grammar không hiểu `export type * from` (giai đoạn 0); đổi chữ `type` thành khoảng trắng cùng
# độ dài để số dòng và vị trí không đổi.
_EXPORT_TYPE_STAR = re.compile(rb"\bexport(\s+)type(\s*\*)")


def preprocess(data: bytes) -> bytes:
    """Sửa cú pháp mà grammar chưa hỗ trợ, giữ nguyên độ dài và số dòng."""
    if b"export" not in data or b"type" not in data:
        return data
    return _EXPORT_TYPE_STAR.sub(lambda m: b"export" + m.group(1) + b"    " + m.group(2), data)


@dataclass(slots=True)
class _Frame:
    defs: dict[str, str] = field(default_factory=dict)  # tên -> qualname
    locals: set[str] = field(default_factory=set)
    imports: set[str] = field(default_factory=set)  # chỉ frame cấp module
    # Tên giá trị có kiểu biết được -> (tên kiểu, VIA_*); None nếu khai báo hai lần khác kiểu.
    types: dict[str, tuple[str, str] | None] = field(default_factory=dict)

    def set_type(self, name: str, typed: tuple[str, str] | None) -> None:
        if typed is None:
            if name in self.types:
                self.types[name] = None
            return
        old = self.types.get(name, typed)
        self.types[name] = typed if old == typed else None


@dataclass(frozen=True, slots=True)
class _Ctx:
    scope: str  # qualname nhận lời gọi; "" là file
    prefix: str  # tiền tố qualname cho định nghĩa mới
    parent: str | None  # qualname cha của định nghĩa mới; None là file
    cls: str | None  # class của `this`
    frames: tuple[_Frame, ...]
    module_level: bool = True  # export ở đây là export của module
    describe: tuple[tuple[str, int], ...] = ()  # (tiêu đề, id) các describe bao ngoài
    in_test: bool = False


@dataclass(slots=True)
class _Pending:
    scope: str
    line: int
    kind: str
    path: tuple[str, ...]
    name: str
    cls: str | None
    frames: tuple[_Frame, ...]
    recv_type: str = ""
    recv_via: str = ""


def _text(node: ts.Node | None) -> str:
    return "" if node is None else (node.text or b"").decode("utf-8", "replace")


def _line(node: ts.Node) -> int:
    return node.start_point[0] + 1


def _end_line(node: ts.Node) -> int:
    return node.end_point[0] + 1


def _count_lines(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _pattern_names(node: ts.Node | None, out: set[str]) -> None:
    """Mọi tên được gán trong một mẫu: `x`, `{ a, b: c, ...d }`, `[e = 1]`."""
    if node is None:
        return
    t = node.type
    if t in ("identifier", "shorthand_property_identifier_pattern"):
        out.add(_text(node))
        return
    if t == "pair_pattern":
        _pattern_names(node.child_by_field_name("value"), out)
        return
    if t in ("assignment_pattern", "object_assignment_pattern"):
        _pattern_names(node.child_by_field_name("left"), out)
        return
    if t in ("required_parameter", "optional_parameter"):
        _pattern_names(node.child_by_field_name("pattern"), out)
        return
    if t in ("object_pattern", "array_pattern", "rest_pattern", "formal_parameters"):
        for c in node.named_children:
            _pattern_names(c, out)


def _member_path(node: ts.Node) -> tuple[str, ...] | None:
    """`a.b.c` -> ("a", "b", "c"); `this.m` -> ("this", "m"); None nếu có phần không phải tên
    (`f().g`, `a[0].b`)."""
    t = node.type
    if t in ("identifier", "type_identifier"):
        return (_text(node),)
    if t == "this":
        return ("this",)
    if t == "super":
        return ("super",)
    if t == "member_expression":
        obj = node.child_by_field_name("object")
        prop = node.child_by_field_name("property")
        if obj is None or prop is None:
            return None
        head = _member_path(obj)
        return None if head is None else (*head, _text(prop))
    if t == "nested_identifier":
        return tuple(_text(node).split("."))
    if t == "non_null_expression":  # `a!.b()`
        inner = node.named_children[0] if node.named_children else None
        return None if inner is None else _member_path(inner)
    return None


def _type_name(node: ts.Node) -> str | None:
    """Tên kiểu ở mệnh đề extends/implements: `B`, `ns.B`, `J<T>` -> "J"."""
    t = node.type
    if t in ("identifier", "type_identifier", "member_expression", "nested_type_identifier",
             "nested_identifier"):
        path = _member_path(node) if t == "member_expression" else tuple(_text(node).split("."))
        return None if path is None else ".".join(path)
    if t == "generic_type":
        name = node.child_by_field_name("name")
        return None if name is None else _type_name(name)
    if t == "extends_clause":
        value = node.child_by_field_name("value")
        return None if value is None else _type_name(value)
    return None


def type_text(node: ts.Node | None) -> str | None:
    """Tên kiểu dùng để resolve receiver: `A`, `ns.A`, `Repo<T>` -> "Repo", `A | null |
    undefined` -> "A". None với kiểu không cho biết class nào: union nhiều kiểu, intersection,
    mảng, kiểu hàm, object literal, `any`, `string`..."""
    if node is None:
        return None
    t = node.type
    if t == "type_annotation":
        inner = node.named_children[0] if node.named_children else None
        return type_text(inner)
    if t in ("type_identifier", "nested_type_identifier", "identifier"):
        return _text(node)
    if t == "generic_type":
        return type_text(node.child_by_field_name("name"))
    if t == "parenthesized_type":
        inner = node.named_children[0] if node.named_children else None
        return type_text(inner)
    if t == "union_type":
        members: list[ts.Node] = []
        stack = list(node.named_children)
        while stack:
            m = stack.pop()
            if m.type == "union_type":
                stack.extend(m.named_children)
            elif not (m.type == "literal_type" and _text(m) in ("null", "undefined")) and not (
                    m.type == "predefined_type" and _text(m) in ("null", "undefined", "void")):
                members.append(m)
        return type_text(members[0]) if len(members) == 1 else None
    return None


def _assigned_type(value: ts.Node | None) -> tuple[str, str] | None:
    """Kiểu của giá trị gán: `new A()` -> (A, assigned); `x as A` -> (A, annotation)."""
    if value is None:
        return None
    if value.type == "await_expression" and value.named_children:
        value = value.named_children[0]
    if value.type == "new_expression":
        ctor = value.child_by_field_name("constructor")
        path = _member_path(ctor) if ctor is not None else None
        return (".".join(path), VIA_ASSIGNED) if path and path[0] not in ("this",
                                                                          "super") else None
    if value.type in ("as_expression", "satisfies_expression") and len(value.named_children) > 1:
        name = type_text(value.named_children[-1])
        return (name, VIA_ANNOTATION) if name else None
    return None


def _decorator_name(node: ts.Node) -> str | None:
    """`@Get()` -> "Get", `@Nest.Injectable()` -> "Nest.Injectable"."""
    inner = node.named_children[0] if node.named_children else None
    if inner is None:
        return None
    if inner.type == "call_expression":
        inner = inner.child_by_field_name("function") or inner
    path = _member_path(inner)
    return None if path is None else ".".join(path)


def _member_name(node: ts.Node | None) -> str | None:
    """Tên method hoặc field; None với tên tính toán `[Symbol.iterator]`."""
    if node is None:
        return None
    if node.type in ("property_identifier", "private_property_identifier", "identifier"):
        return _text(node)
    if node.type == "string":
        return literal_string(node)
    if node.type == "number":
        return _text(node)
    return None


class _Extractor:
    def __init__(self, rel_path: str, language: str, data: bytes, root: ts.Node,
                 is_test_file: bool) -> None:
        self.out = TsFile(rel_path=rel_path, language=language, lines=_count_lines(data),
                          has_error=root.has_error, is_test_file=is_test_file)
        self.module = _Frame()
        self.pending: list[_Pending] = []
        self.quals: set[str] = set()
        self.test_count = 0
        self.describe_count = 0
        self.tests: list[tuple[str, tuple[int, ...]]] = []  # (qualname, id describe bao ngoài)
        self.hooks: dict[int, list[str]] = {}  # id describe (0 là cấp file) -> qualname hook

    # --- kết quả ---------------------------------------------------------------------------

    def run(self, root: ts.Node) -> TsFile:
        ctx = _Ctx(scope="", prefix="", parent=None, cls=None, frames=(self.module,))
        self._children(root, ctx)
        for p in self.pending:
            bound = self._bind(p)
            (self.out.refs if p.kind == REF else self.out.calls).append(bound)
        self.out.module_defs = dict(self.module.defs)
        for test, describes in self.tests:
            for d in (0, *describes):
                for hook in self.hooks.get(d, []):
                    self.out.fixture_uses.append((test, hook))
        return self.out

    def _bind(self, p: _Pending) -> TsCall:
        if not p.path:
            return TsCall(p.scope, p.line, p.kind, (), p.name, B_NONE, cls=p.cls,
                          recv_type=p.recv_type, recv_via=p.recv_via)
        head = p.path[0]
        if head == "this":
            return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_THIS, cls=p.cls)
        if head == "super":
            return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_SUPER, cls=p.cls)
        for frame in reversed(p.frames):
            if head in frame.defs:
                return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_DEF, frame.defs[head],
                              cls=p.cls)
            if head in frame.locals:
                typed = frame.types.get(head) if len(p.path) == 2 else None
                return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_LOCAL, cls=p.cls,
                              recv_type=typed[0] if typed else "",
                              recv_via=typed[1] if typed else "")
            if head in frame.imports:
                return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_IMPORT, cls=p.cls)
        return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_FREE, cls=p.cls)

    def _add_def(self, name: str, form: str, node: ts.Node, ctx: _Ctx, *,
                 register: bool = True, qualname: str | None = None,
                 decorators: list[str] | None = None, is_static: bool = False) -> str:
        qual = qualname if qualname is not None else ctx.prefix + name
        if register:
            ctx.frames[-1].defs.setdefault(name, qual)
        if qual not in self.quals:  # trùng tên: giữ định nghĩa đầu tiên
            self.quals.add(qual)
            parent = None if form in (F_TEST, F_HOOK) else ctx.parent
            self.out.defs.append(TsDef(qual, name, form, _line(node), _end_line(node), parent,
                                       decorators=decorators or [], is_static=is_static))
        return qual

    def _def(self, qual: str) -> TsDef | None:
        return next((d for d in reversed(self.out.defs) if d.qualname == qual), None)

    def _record(self, node: ts.Node, kind: str, path: tuple[str, ...] | None, name: str,
                ctx: _Ctx, recv: tuple[str, str] | None = None) -> None:
        self.pending.append(_Pending(ctx.scope, _line(node), kind, path or (), name, ctx.cls,
                                     ctx.frames, recv[0] if recv else "",
                                     recv[1] if recv else ""))

    def _reference(self, node: ts.Node, ctx: _Ctx) -> None:
        """Tên hàm truyền như giá trị: `f`, `ns.f`, `this.m`. Biểu thức khác bỏ qua."""
        if node.type not in ("identifier", "member_expression"):
            return
        path = _member_path(node)
        if path and path[0] != "super" and (path[0] != "this" or len(path) == 2) and (
                path != ("this",)):
            self._record(node, REF, path, path[-1], ctx)

    # --- duyệt -----------------------------------------------------------------------------

    def _children(self, node: ts.Node, ctx: _Ctx) -> None:
        for c in node.named_children:
            self._visit(c, ctx)

    def _visit(self, node: ts.Node, ctx: _Ctx) -> None:
        t = node.type
        if t in _SKIP:
            return
        if t == "import_statement":
            self._import(node)
        elif t == "export_statement":
            self._export(node, ctx)
        elif t in _FUNCTION_DECLS:
            name = _text(node.child_by_field_name("name"))
            if name:
                qual = self._add_def(name, F_FUNCTION, node, ctx)
                self._function(node, ctx, qual)
            else:
                self._function(node, ctx, None)
        elif t in _CLASS_DECLS:
            self._class(node, ctx, _text(node.child_by_field_name("name")) or None, [])
        elif t == "class":
            self._class(node, ctx, None, [], register=False)
        elif t == "interface_declaration":
            self._interface(node, ctx)
        elif t == "enum_declaration":
            name = _text(node.child_by_field_name("name"))
            if name:
                self._add_def(name, F_ENUM, node, ctx)
        elif t in ("internal_module", "module"):
            self._namespace(node, ctx)
        elif t in ("lexical_declaration", "variable_declaration"):
            for d in node.named_children:
                if d.type == "variable_declarator":
                    self._declarator(d, ctx)
        elif t == "call_expression":
            self._call(node, ctx)
        elif t == "new_expression":
            ctor = node.child_by_field_name("constructor")
            path = _member_path(ctor) if ctor is not None else None
            self._record(node, NEW, path, path[-1] if path else "", ctx)
            if path is None and ctor is not None:
                self._visit(ctor, ctx)
            args = node.child_by_field_name("arguments")
            if args is not None:
                self._children(args, ctx)
        elif t in ("jsx_opening_element", "jsx_self_closing_element"):
            self._jsx(node, ctx)
        elif t in _FUNCTIONS:
            self._function(node, ctx, None)
        elif t == "method_definition":  # method của object literal: không thành node
            self._function(node, replace(ctx, cls=None), None)
        elif t == "catch_clause":
            param = node.child_by_field_name("parameter")
            _pattern_names(param, ctx.frames[-1].locals)
            body = node.child_by_field_name("body")
            if body is not None:
                self._visit(body, ctx)
        elif t == "for_in_statement":
            _pattern_names(node.child_by_field_name("left"), ctx.frames[-1].locals)
            self._children(node, ctx)
        else:
            self._children(node, ctx)

    def _function(self, node: ts.Node, ctx: _Ctx, qual: str | None, *,
                  cls: str | None = None, is_method: bool = False,
                  owner: TsDef | None = None) -> None:
        """Thân hàm, method hoặc arrow function. `qual` None: hàm ẩn danh, lời gọi trong đó
        thuộc phạm vi có tên bao ngoài. `owner`: class có constructor này, để ghi field khai
        báo qua tham số (`constructor(private repo: Repo)`)."""
        frame = _Frame()
        params = node.child_by_field_name("parameters")
        single = node.child_by_field_name("parameter")  # `x => ...`
        _pattern_names(params, frame.locals)
        _pattern_names(single, frame.locals)
        for p in params.named_children if params is not None else []:
            if p.type not in ("required_parameter", "optional_parameter"):
                continue
            pattern = p.child_by_field_name("pattern")
            name = type_text(p.child_by_field_name("type"))
            if pattern is None or pattern.type != "identifier" or not name:
                continue
            frame.set_type(_text(pattern), (name, VIA_ANNOTATION))
            if owner is not None and any(c.type in ("accessibility_modifier", "readonly")
                                         for c in p.children):
                owner.fields.setdefault(_text(pattern), (name, VIA_ANNOTATION))
        if is_method:
            this_cls = cls
        elif node.type == "arrow_function":
            this_cls = ctx.cls
        else:
            this_cls = None
        inner = _Ctx(
            scope=qual if qual is not None else ctx.scope,
            prefix=f"{qual}." if qual is not None else ctx.prefix,
            parent=qual if qual is not None else ctx.parent,
            cls=this_cls, frames=(*ctx.frames, frame), module_level=False,
            describe=ctx.describe, in_test=ctx.in_test)
        if params is not None:
            self._children(params, inner)  # giá trị mặc định, decorator của tham số
        body = node.child_by_field_name("body")
        if body is not None:
            self._visit(body, inner)

    def _class(self, node: ts.Node, ctx: _Ctx, name: str | None, decorators: list[str],
               register: bool = True) -> str | None:
        decorators = [*decorators, *(n for n in (_decorator_name(c) for c in node.children
                                                if c.type == "decorator") if n)]
        qual: str | None = None
        if name:
            qual = self._add_def(name, F_CLASS, node, ctx, register=register,
                                 decorators=decorators)
            d = self._def(qual)
            if d is not None and d.line == _line(node):
                self._heritage(node, d)
        member_ctx = _Ctx(scope=qual if qual else ctx.scope,
                          prefix=f"{qual}." if qual else ctx.prefix,
                          parent=qual if qual else ctx.parent, cls=qual,
                          frames=ctx.frames, module_level=False, describe=ctx.describe,
                          in_test=ctx.in_test)
        body = node.child_by_field_name("body")
        if body is not None:
            self._class_body(body, member_ctx, qual)
        return qual

    def _heritage(self, node: ts.Node, d: TsDef) -> None:
        for h in node.named_children:
            if h.type != "class_heritage":
                continue
            for c in h.named_children:
                if c.type == "extends_clause":
                    value = c.child_by_field_name("value")
                    name = _type_name(value) if value is not None else None
                    if name:
                        d.extends.append(name)
                elif c.type == "implements_clause":
                    d.implements.extend(n for n in (_type_name(x) for x in c.named_children)
                                        if n)
                else:  # JS: `class A extends B` không có extends_clause
                    name = _type_name(c)
                    if name:
                        d.extends.append(name)

    def _class_body(self, body: ts.Node, ctx: _Ctx, cls: str | None) -> None:
        pending: list[str] = []
        for m in body.named_children:
            t = m.type
            if t == "decorator":
                name = _decorator_name(m)
                if name:
                    pending.append(name)
                self._children(m, ctx)  # đối số của decorator có thể có lời gọi
                continue
            decorators = [*pending, *(n for n in (_decorator_name(c) for c in m.children
                                                  if c.type == "decorator") if n)]
            pending = []
            is_static = any(c.type == "static" for c in m.children)
            if t == "method_definition":
                name = _member_name(m.child_by_field_name("name"))
                if name and cls:
                    qual = self._add_def(name, F_METHOD, m, ctx, register=False,
                                         decorators=decorators, is_static=is_static)
                    owner = self._def(cls) if name == "constructor" else None
                    self._function(m, ctx, qual, cls=cls, is_method=True, owner=owner)
                else:
                    self._function(m, ctx, None, cls=cls, is_method=True)
            elif t in ("public_field_definition", "field_definition"):
                name_node = m.child_by_field_name("name") or m.child_by_field_name("property")
                name = _member_name(name_node)
                value = m.child_by_field_name("value")
                owner = self._def(cls) if cls else None
                if owner is not None and name and not is_static:
                    annotated = type_text(m.child_by_field_name("type"))
                    typed = (annotated, VIA_ANNOTATION) if annotated else _assigned_type(value)
                    if typed is not None:
                        owner.fields.setdefault(name, typed)
                if value is None:
                    continue
                if value.type in _FUNCTIONS and name and cls:
                    qual = self._add_def(name, F_METHOD, m, ctx, register=False,
                                         decorators=decorators, is_static=is_static)
                    self._function(value, ctx, qual, cls=cls if value.type == "arrow_function"
                                   else None, is_method=True)
                else:
                    self._visit(value, ctx)
            elif t in _SKIP:
                continue
            else:  # khối static, phần tử khác
                self._visit(m, ctx)

    def _interface(self, node: ts.Node, ctx: _Ctx) -> None:
        name = _text(node.child_by_field_name("name"))
        if not name:
            return
        qual = self._add_def(name, F_INTERFACE, node, ctx)
        d = self._def(qual)
        if d is None or d.line != _line(node):
            return
        for c in node.named_children:
            if c.type == "extends_type_clause":
                d.extends.extend(n for n in (_type_name(x) for x in c.named_children) if n)

    def _namespace(self, node: ts.Node, ctx: _Ctx) -> None:
        name_node = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name_node is None or name_node.type == "string" or body is None:
            return  # `declare module "x" { }`: khai báo kiểu
        full = _text(name_node)
        head = full.split(".")[0]
        qual = ctx.prefix + full
        ctx.frames[-1].defs.setdefault(head, ctx.prefix + head)
        self._add_def(full, F_NAMESPACE, node, ctx, register=False, qualname=qual)
        inner = replace(ctx, prefix=f"{qual}.", frames=(*ctx.frames, _Frame()),
                        module_level=False)
        self._children(body, inner)

    def _declarator(self, node: ts.Node, ctx: _Ctx) -> None:
        name_node = node.child_by_field_name("name")
        value = node.child_by_field_name("value")
        if name_node is None:
            return
        if value is not None and self._require(name_node, value, ctx):
            return
        if name_node.type == "identifier" and value is not None:
            name = _text(name_node)
            if value.type in _FUNCTIONS:
                qual = self._add_def(name, F_FUNCTION, node, ctx)
                self._function(value, ctx, qual)
                return
            if value.type == "class":
                self._class(value, ctx, name, [])
                return
        _pattern_names(name_node, ctx.frames[-1].locals)
        if name_node.type == "identifier":
            annotated = type_text(node.child_by_field_name("type"))
            typed = (annotated, VIA_ANNOTATION) if annotated else _assigned_type(value)
            ctx.frames[-1].set_type(_text(name_node), typed)
        if value is not None:
            self._visit(value, ctx)

    def _require(self, name_node: ts.Node, value: ts.Node, ctx: _Ctx) -> bool:
        """`const x = require("m")`, `const { a, b: c } = require("m")`."""
        spec = _require_specifier(value)
        if spec is None:
            return False
        line = _line(value)
        if name_node.type == "identifier":
            pairs = [(_text(name_node), NAMESPACE)]
        elif name_node.type == "object_pattern":
            pairs = []
            for c in name_node.named_children:
                if c.type == "shorthand_property_identifier_pattern":
                    pairs.append((_text(c), _text(c)))
                elif c.type == "pair_pattern":
                    key = _member_name(c.child_by_field_name("key"))
                    val = c.child_by_field_name("value")
                    if key and val is not None and val.type == "identifier":
                        pairs.append((_text(val), key))
        else:
            pairs = []
        if not pairs:
            self.out.imports.append(TsImport(spec, REQUIRE, line))
            _pattern_names(name_node, ctx.frames[-1].locals)
            return True
        for local, imported in pairs:
            imp = TsImport(spec, REQUIRE, line, local, imported)
            self.out.imports.append(imp)
            if len(ctx.frames) == 1:
                self.module.imports.add(local)
                self.out.import_bindings.setdefault(local, imp)
            else:  # require trong hàm: chỉ vẽ cạnh IMPORTS, tên là giá trị cục bộ
                ctx.frames[-1].locals.add(local)
        return True

    # --- import, export --------------------------------------------------------------------

    def _import(self, node: ts.Node) -> None:
        line = _line(node)
        type_only = any(c.type == "type" for c in node.children)
        source = node.child_by_field_name("source")
        for c in node.named_children:
            if c.type == "import_require_clause":  # `import x = require("m")`
                src = c.child_by_field_name("source")
                ident = next((x for x in c.named_children if x.type == "identifier"), None)
                spec = literal_string(src) if src is not None else None
                if spec is not None and ident is not None:
                    self._bind_import(TsImport(spec, STATIC, line, _text(ident), NAMESPACE,
                                               type_only))
                return
        spec = literal_string(source) if source is not None else None
        if spec is None:
            return
        clause = next((c for c in node.named_children if c.type == "import_clause"), None)
        if clause is None:
            self.out.imports.append(TsImport(spec, SIDE_EFFECT, line, type_only=type_only))
            return
        for c in clause.named_children:
            if c.type == "identifier":
                self._bind_import(TsImport(spec, STATIC, line, _text(c), DEFAULT, type_only))
            elif c.type == "namespace_import":
                ident = next((x for x in c.named_children if x.type == "identifier"), None)
                if ident is not None:
                    self._bind_import(TsImport(spec, STATIC, line, _text(ident), NAMESPACE,
                                               type_only))
            elif c.type == "named_imports":
                for s in c.named_children:
                    if s.type != "import_specifier":
                        continue
                    imported = _member_name(s.child_by_field_name("name")) or ""
                    alias = s.child_by_field_name("alias")
                    local = _text(alias) if alias is not None else imported
                    spec_type = type_only or any(x.type == "type" for x in s.children)
                    if local:
                        self._bind_import(TsImport(spec, STATIC, line, local, imported,
                                                   spec_type))

    def _bind_import(self, imp: TsImport) -> None:
        self.out.imports.append(imp)
        if imp.local:
            self.out.type_bindings.setdefault(imp.local, imp)
        if not imp.type_only and imp.local:
            self.module.imports.add(imp.local)
            self.out.import_bindings.setdefault(imp.local, imp)

    def _export(self, node: ts.Node, ctx: _Ctx) -> None:
        is_default = any(c.type == "default" for c in node.children)
        decorators = [n for n in (_decorator_name(c) for c in node.children
                                  if c.type == "decorator") if n]
        exports: list[TsExport] = []
        declaration = node.child_by_field_name("declaration")
        value = node.child_by_field_name("value")
        source = node.child_by_field_name("source")
        spec = literal_string(source) if source is not None else None
        if declaration is not None:
            for name in self._declared(declaration, ctx, decorators):
                exports.append(TsExport(DEFAULT if is_default else name, local=name))
        elif value is not None and is_default:
            exports.append(TsExport(DEFAULT, local=self._default_value(value, ctx,
                                                                         decorators)))
        elif spec is not None:
            self.out.imports.append(TsImport(spec, STATIC, _line(node)))
            clause = next((c for c in node.named_children if c.type == "export_clause"), None)
            ns = next((c for c in node.named_children if c.type == "namespace_export"), None)
            if clause is not None:
                for s in clause.named_children:
                    if s.type == "export_specifier":
                        name = _member_name(s.child_by_field_name("name")) or ""
                        alias = s.child_by_field_name("alias")
                        exported = _member_name(alias) if alias is not None else name
                        if name and exported:
                            exports.append(TsExport(exported, specifier=spec, imported=name))
            elif ns is not None:
                ident = next((x for x in ns.named_children if x.type in ("identifier",
                                                                          "string")), None)
                if ident is not None:
                    exports.append(TsExport(_member_name(ident) or _text(ident),
                                            specifier=spec, imported=NAMESPACE))
            else:
                exports.append(TsExport(NAMESPACE, specifier=spec, imported=NAMESPACE))
        else:
            clause = next((c for c in node.named_children if c.type == "export_clause"), None)
            if clause is not None:
                for s in clause.named_children:
                    if s.type == "export_specifier":
                        name = _member_name(s.child_by_field_name("name")) or ""
                        alias = s.child_by_field_name("alias")
                        exported = _member_name(alias) if alias is not None else name
                        if name and exported:
                            exports.append(TsExport(exported, local=name))
            else:  # `export = X` (giai đoạn 3) và dạng khác: chỉ lấy lời gọi bên trong
                self._children(node, ctx)
        if ctx.module_level:
            self.out.exports.extend(exports)

    def _declared(self, decl: ts.Node, ctx: _Ctx, decorators: list[str]) -> list[str]:
        """Xử lý khai báo sau `export` và trả về các tên được khai báo."""
        t = decl.type
        if t in _CLASS_DECLS:
            name = _text(decl.child_by_field_name("name"))
            self._class(decl, ctx, name or None, decorators)
            return [name] if name else []
        if t in ("lexical_declaration", "variable_declaration"):
            names: set[str] = set()
            for d in decl.named_children:
                if d.type == "variable_declarator":
                    _pattern_names(d.child_by_field_name("name"), names)
            self._visit(decl, ctx)
            return sorted(names)
        if t in ("internal_module", "module"):
            name_node = decl.child_by_field_name("name")
            self._visit(decl, ctx)
            return [_text(name_node).split(".")[0]] if name_node is not None else []
        name_node = decl.child_by_field_name("name")
        self._visit(decl, ctx)
        if t in (*_FUNCTION_DECLS, "interface_declaration", "enum_declaration",
                 "type_alias_declaration") and name_node is not None:
            return [_text(name_node)]
        return []

    def _default_value(self, value: ts.Node, ctx: _Ctx, decorators: list[str]) -> str | None:
        """`export default <value>`: tên cục bộ được export, None nếu là biểu thức khác."""
        t = value.type
        if t in _FUNCTIONS:
            name = _text(value.child_by_field_name("name")) or DEFAULT
            qual = self._add_def(name, F_FUNCTION, value, ctx)
            self._function(value, ctx, qual)
            return name
        if t == "class":
            name = _text(value.child_by_field_name("name")) or DEFAULT
            self._class(value, ctx, name, decorators)
            return name
        if t == "identifier":
            return _text(value)
        self._visit(value, ctx)
        return None

    # --- lời gọi ---------------------------------------------------------------------------

    def _call(self, node: ts.Node, ctx: _Ctx) -> None:
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if fn is None:
            self._children(node, ctx)
            return
        if fn.type == "import":  # `import("m")`
            spec = _first_literal(args)
            if spec is not None:
                self.out.imports.append(TsImport(spec, DYNAMIC, _line(node)))
            return
        if fn.type == "identifier" and _text(fn) == "require":
            spec = _first_literal(args)
            if spec is not None:
                self.out.imports.append(TsImport(spec, REQUIRE, _line(node)))
            return
        if self.out.is_test_file:
            tc = classify(node)
            if tc is not None:
                self._test_call(node, tc, ctx)
                return
        if fn.type == "super":
            self._record(node, SUPER_CALL, ("super",), "constructor", ctx)
        else:
            path = _member_path(fn)
            if path is not None:
                self._record(node, CALL, path, path[-1], ctx)
            else:
                prop = fn.child_by_field_name("property") if fn.type == "member_expression" \
                    else None
                obj = fn.child_by_field_name("object") if fn.type == "member_expression" \
                    else None
                recv = _assigned_type(obj) if obj is not None and obj.type == "new_expression" \
                    else None
                self._record(node, CALL, None, _text(prop), ctx, recv)
                self._visit(fn, ctx)
        if args is not None:
            for a in args.named_children:
                self._reference(a, ctx)
            self._visit(args, ctx)

    def _jsx(self, node: ts.Node, ctx: _Ctx) -> None:
        name = node.child_by_field_name("name")
        if name is not None:
            path = _member_path(name)
            # Thẻ chữ thường (`<div>`) là phần tử HTML, không phải component.
            if path and (len(path) > 1 or path[0][:1].isupper()):
                self._record(node, JSX, path, path[-1], ctx)
        for c in node.named_children:
            if name is not None and c.id == name.id:
                continue
            if c.type == "jsx_attribute":
                expr = next((x for x in c.named_children if x.type == "jsx_expression"), None)
                inner = expr.named_children[0] if expr is not None and expr.named_children \
                    else None
                if inner is not None:
                    self._reference(inner, ctx)
            self._visit(c, ctx)

    def _test_call(self, node: ts.Node, tc: TestCall, ctx: _Ctx) -> None:
        cb = tc.callback
        if tc.kind == DESCRIBE:
            self.describe_count += 1
            title = tc.title if tc.title is not None else f"describe@{self.describe_count}"
            inner = replace(ctx, describe=(*ctx.describe, (_clean(title), self.describe_count)))
            if cb is not None:
                self._function(cb, inner, None)
            return
        titles = [t for t, _ in ctx.describe]
        if tc.kind == TEST:
            if ctx.in_test:  # `it` lồng trong `it`: không tách node
                if cb is not None:
                    self._function(cb, ctx, None)
                return
            self.test_count += 1
            title = tc.title if tc.title is not None else f"test@{self.test_count}"
            qual = self._unique(" > ".join([*titles, _clean(title)]))
            self._add_def(qual, F_TEST, node, ctx, register=False, qualname=qual)
            self.tests.append((qual, tuple(i for _, i in ctx.describe)))
            if cb is not None:
                self._function(cb, replace(ctx, in_test=True), qual)
            return
        if tc.kind == HOOK:
            qual = " > ".join([*titles, tc.hook])
            self._add_def(qual, F_HOOK, node, ctx, register=False, qualname=qual)
            key = ctx.describe[-1][1] if ctx.describe else 0
            hooks = self.hooks.setdefault(key, [])
            if qual not in hooks:
                hooks.append(qual)
            if cb is not None:
                self._function(cb, ctx, qual)

    def _unique(self, qual: str) -> str:
        if qual not in self.quals:
            return qual
        n = 2
        while f"{qual} #{n}" in self.quals:
            n += 1
        return f"{qual} #{n}"


def _clean(title: str) -> str:
    """Tiêu đề trong qualname: bỏ `::` (dấu phân cách file và tên trong ID node)."""
    return " ".join(title.replace("::", ":").split())


def _first_literal(args: ts.Node | None) -> str | None:
    if args is None:
        return None
    first = next((a for a in args.named_children if a.type != "comment"), None)
    return literal_string(first) if first is not None else None


def _require_specifier(value: ts.Node) -> str | None:
    if value.type != "call_expression":
        return None
    fn = value.child_by_field_name("function")
    if fn is None or fn.type != "identifier" or _text(fn) != "require":
        return None
    return _first_literal(value.child_by_field_name("arguments"))


def extract(tree: ts.Tree, rel_path: str, language: str, data: bytes,
            is_test_file: bool = False) -> TsFile:
    return _Extractor(rel_path, language, data, tree.root_node, is_test_file).run(
        tree.root_node)
