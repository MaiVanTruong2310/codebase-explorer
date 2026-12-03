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
    F_OBJECT,
    F_TEST,
    JSX,
    MODULE_EXPORTS,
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
# Dạng không thành node (chỉ để resolve `NS.f()`, `obj.f()`): khi trùng tên với một định nghĩa
# thành node (declaration merging `namespace Foo` + `function Foo`), định nghĩa sau thay chỗ.
_NON_NODE_FORMS = frozenset({F_NAMESPACE, F_OBJECT})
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
    # Tên giá trị gán từ kết quả một lời gọi -> lời gọi gốc của chuỗi (T9); None nếu khai báo
    # nhiều lần.
    origins: dict[str, _Pending | None] = field(default_factory=dict)

    def set_type(self, name: str, typed: tuple[str, str] | None) -> None:
        if typed is None:
            if name in self.types:
                self.types[name] = None
            return
        old = self.types.get(name, typed)
        self.types[name] = typed if old == typed else None

    def set_origin(self, name: str, root: _Pending | None) -> None:
        self.origins[name] = None if name in self.origins else root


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
    root: _Pending | None = None  # lời gọi gốc của chuỗi (TsCall.recv_root)


# Độ sâu tối đa khi gắn binding cho lời gọi gốc qua biến (`a = f(); b = a.g(); b.h()`).
_MAX_ORIGIN_DEPTH = 8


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
    if t == "predefined_type":  # T10: `string`, `number`... là kiểu dựng sẵn
        name = _text(node)
        return name if name in _PRIMITIVE_TYPES else None
    if t in ("array_type", "tuple_type", "readonly_type"):
        return "Array"
    if t == "literal_type":  # `"a"`, `1`, `true`
        inner = node.named_children[0] if node.named_children else None
        return _LITERAL_TYPES.get(inner.type) if inner is not None else None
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
        names = {type_text(m) for m in members}
        # Một kiểu, hoặc nhiều literal cùng loại (`"a" | "b"` là string).
        return names.pop() if len(names) == 1 else None
    return None


_PRIMITIVE_TYPES = frozenset({"string", "number", "boolean", "bigint", "symbol"})
_LITERAL_TYPES = {"string": "string", "template_string": "string", "number": "number",
                  "true": "boolean", "false": "boolean"}
# Giá trị literal làm receiver hoặc giá trị gán (T10): `"a".split()`, `const xs = []`.
_LITERAL_VALUES = {**_LITERAL_TYPES, "array": "Array", "regex": "RegExp"}


def _assigned_type(value: ts.Node | None) -> tuple[str, str] | None:
    """Kiểu của giá trị gán: `new A()` -> (A, assigned); `x as A` -> (A, annotation)."""
    # `(x as A).m()`, `(new A()).m()`: TS bắt buộc ngoặc khi gọi method trên các biểu thức này.
    value = _unparen(value)
    if value is None:
        return None
    if value.type == "await_expression" and value.named_children:
        value = _unparen(value.named_children[0])
        if value is None:
            return None
    if value.type == "new_expression":
        ctor = value.child_by_field_name("constructor")
        path = _member_path(ctor) if ctor is not None else None
        return (".".join(path), VIA_ASSIGNED) if path and path[0] not in ("this",
                                                                          "super") else None
    if value.type in ("as_expression", "satisfies_expression") and len(value.named_children) > 1:
        name = type_text(value.named_children[-1])
        return (name, VIA_ANNOTATION) if name else None
    literal = _LITERAL_VALUES.get(value.type)
    return (literal, VIA_ASSIGNED) if literal else None


def _chain_root(node: ts.Node | None) -> ts.Node | None:
    """Lời gọi gốc mà một biểu thức được lấy ra từ kết quả của nó (T9): `a.b().c.d` -> lời gọi
    `a.b()`; `(await f())[0]` -> `f()`. Lời gọi gốc phải có tên (`f`, `a.b`). None nếu biểu
    thức không bắt nguồn từ lời gọi (`x.y`, `this.a`)."""
    for _ in range(64):
        if node is None:
            return None
        t = node.type
        if t in ("await_expression", "parenthesized_expression", "non_null_expression",
                 "as_expression", "satisfies_expression"):
            node = node.named_children[0] if node.named_children else None
        elif t in ("member_expression", "subscript_expression"):
            node = node.child_by_field_name("object")
        elif t == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is None:
                return None
            fn = _unwrap_generic_callee(node, fn)
            if fn.type in ("import", "super") or (fn.type == "identifier"
                                                  and _text(fn) == "require"):
                return None
            if _member_path(fn) is not None:
                return node
            node = fn
        else:
            return None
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
        self.namespaces: list[str] = []  # qualname của mọi `namespace X { }` đã gặp
        self.test_count = 0
        self.describe_count = 0
        self.tests: list[tuple[str, tuple[int, ...]]] = []  # (qualname, id describe bao ngoài)
        self.hooks: dict[int, list[str]] = {}  # id describe (0 là cấp file) -> qualname hook

    # --- kết quả ---------------------------------------------------------------------------

    def run(self, root: ts.Node) -> TsFile:
        ctx = _Ctx(scope="", prefix="", parent=None, cls=None, frames=(self.module,))
        self._children(root, ctx)
        self._merge_namespaces()
        for p in self.pending:
            bound = self._bind(p)
            (self.out.refs if p.kind == REF else self.out.calls).append(bound)
        self.out.module_defs = dict(self.module.defs)
        for test, describes in self.tests:
            for d in (0, *describes):
                for hook in self.hooks.get(d, []):
                    self.out.fixture_uses.append((test, hook))
        return self.out

    def _merge_namespaces(self) -> None:
        """Namespace gộp với hàm cùng tên (`function Foo` + `namespace Foo { export function
        x }`): `Foo.x` là thuộc tính của hàm, nên đánh dấu `prop` để `Foo.x()` resolve được."""
        for qual in self.namespaces:
            owner = self._def(qual)
            if owner is None or owner.form in _NON_NODE_FORMS:
                continue
            for d in self.out.defs:
                if d.qualname == f"{qual}.{d.name}":
                    d.prop = True

    def _bind(self, p: _Pending, depth: int = 0) -> TsCall:
        if not p.path:
            root = self._bind(p.root, depth + 1) if p.root is not None and (
                depth < _MAX_ORIGIN_DEPTH) else None
            return TsCall(p.scope, p.line, p.kind, (), p.name, B_NONE, cls=p.cls,
                          recv_type=p.recv_type, recv_via=p.recv_via, recv_root=root)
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
                origin = frame.origins.get(head) if typed is None and len(p.path) > 1 else None
                root = self._bind(origin, depth + 1) if origin is not None and (
                    depth < _MAX_ORIGIN_DEPTH) else None
                return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_LOCAL, cls=p.cls,
                              recv_type=typed[0] if typed else "",
                              recv_via=typed[1] if typed else "", recv_root=root)
            if head in frame.imports:
                return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_IMPORT, cls=p.cls)
        return TsCall(p.scope, p.line, p.kind, p.path, p.name, B_FREE, cls=p.cls)

    def _add_def(self, name: str, form: str, node: ts.Node, ctx: _Ctx, *,
                 register: bool = True, qualname: str | None = None,
                 decorators: list[str] | None = None, is_static: bool = False) -> str:
        qual = qualname if qualname is not None else ctx.prefix + name
        if register:
            ctx.frames[-1].defs.setdefault(name, qual)
        parent = None if form in (F_TEST, F_HOOK) else ctx.parent
        if qual not in self.quals:  # trùng tên: giữ định nghĩa đầu tiên
            self.quals.add(qual)
            self.out.defs.append(TsDef(qual, name, form, _line(node), _end_line(node), parent,
                                       decorators=decorators or [], is_static=is_static))
            return qual
        old = self._def(qual)
        if old is not None and old.form in _NON_NODE_FORMS and form not in _NON_NODE_FORMS:
            # Declaration merging: nếu giữ namespace (không thành node), thân hàm hoặc method
            # của class cùng tên sẽ trỏ tới node không tồn tại.
            old.form, old.line, old.end_line = form, _line(node), _end_line(node)
            old.parent, old.decorators, old.is_static = parent, decorators or [], is_static
        return qual

    def _def(self, qual: str) -> TsDef | None:
        return next((d for d in reversed(self.out.defs) if d.qualname == qual), None)

    def _record(self, node: ts.Node, kind: str, path: tuple[str, ...] | None, name: str,
                ctx: _Ctx, recv: tuple[str, str] | None = None,
                root: _Pending | None = None) -> None:
        self.pending.append(_Pending(ctx.scope, _line(node), kind, path or (), name, ctx.cls,
                                     ctx.frames, recv[0] if recv else "",
                                     recv[1] if recv else "", root))

    def _root(self, expr: ts.Node | None, ctx: _Ctx) -> _Pending | None:
        """Lời gọi gốc của chuỗi (T9) dưới dạng chờ gắn binding; không ghi vào danh sách lời
        gọi (lời gọi đó đã được ghi khi duyệt tới nó)."""
        call = _chain_root(expr)
        if call is None:
            return None
        fn = call.child_by_field_name("function")
        path = _member_path(_unwrap_generic_callee(call, fn)) if fn is not None else None
        if not path:
            return None
        return _Pending(ctx.scope, _line(call), CALL, path, path[-1], ctx.cls, ctx.frames)

    def _reference(self, node: ts.Node, ctx: _Ctx) -> None:
        """Một lần nhắc tới tên mà không gọi: `f`, `ns.f`, `this.m` ở bất kỳ vị trí giá trị nào
        (đối số, giá trị trong object, `return f`, nhánh `a ? f : g`, phép gán, phần tử mảng,
        thuộc tính JSX...). Tên đang được gọi không đi qua đây: `_call`, `new`, `_jsx` ghi riêng
        và không duyệt lại callee. Tên cục bộ, tham số và tên ngoài repo được ghi nhưng
        `resolve_reference` bỏ qua, nên chỉ hàm/method của repo thành cạnh REFERENCES.

        Ý tưởng "mọi lần nhắc tới không phải lời gọi đều là một lần dùng" lấy từ cạnh USAGE của
        codebase-memory-mcp (`extract_usages.c`, xem docs/reference-codebase-memory-mcp.md);
        cách cài đặt trên bộ duyệt và resolver là của dự án này."""
        path = _member_path(node)
        if path and path[0] != "super" and (path[0] != "this" or len(path) == 2) and (
                path != ("this",)):
            self._record(node, REF, path, path[-1], ctx)

    def _reference_name(self, node: ts.Node, ctx: _Ctx) -> None:
        name = _text(node)
        if name:
            self._record(node, REF, (name,), name, ctx)

    # --- duyệt -----------------------------------------------------------------------------

    def _children(self, node: ts.Node, ctx: _Ctx) -> None:
        for c in node.named_children:
            self._visit(c, ctx)

    def _visit(self, node: ts.Node, ctx: _Ctx) -> None:
        t = node.type
        if t in _SKIP:
            if t == "type_alias_declaration":
                name = _text(node.child_by_field_name("name"))
                if name:
                    self.out.type_aliases.add(name)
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
        elif t == "assignment_expression":
            if not self._assignment(node, ctx):
                self._children(node, ctx)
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
        elif t == "identifier":
            self._reference(node, ctx)
        elif t == "member_expression":
            # Cả chuỗi `a.b.c` là một lần dùng; không ghi thêm `a`, `a.b`. Chuỗi có phần không
            # phải tên (`f().g`, `a[0].b`) thì duyệt vào trong để lấy lời gọi và tên bên trong.
            if _member_path(node) is not None:
                self._reference(node, ctx)
            else:
                self._children(node, ctx)
        elif t == "shorthand_property_identifier":  # `{ f }`
            self._reference_name(node, ctx)
        elif t == "jsx_closing_element":  # `</Comp>`: thẻ mở đã ghi lời gọi JSX
            pass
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
        self._heritage_calls(node, ctx)
        member_ctx = _Ctx(scope=qual if qual else ctx.scope,
                          prefix=f"{qual}." if qual else ctx.prefix,
                          parent=qual if qual else ctx.parent, cls=qual,
                          frames=ctx.frames, module_level=False, describe=ctx.describe,
                          in_test=ctx.in_test)
        body = node.child_by_field_name("body")
        if body is not None:
            self._class_body(body, member_ctx, qual)
        return qual

    def _heritage_calls(self, node: ts.Node, ctx: _Ctx) -> None:
        """Biểu thức không phải tên kiểu sau `extends` (mixin `PartialType(CreateUserDto)`,
        `Mixin(Base)`): chạy khi định nghĩa class, nên lời gọi và tên bên trong được ghi cho
        phạm vi bao ngoài class."""
        for h in node.named_children:
            if h.type != "class_heritage":
                continue
            for c in h.named_children:
                if c.type == "implements_clause":
                    continue
                value = c.child_by_field_name("value") if c.type == "extends_clause" else c
                if value is not None and _type_name(value) is None:
                    self._visit(value, ctx)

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
        # `namespace A.B.C`: cần cả namespace trung gian `A`, `A.B` để `A.B.f()` đi được từng bước.
        parts = full.split(".")
        for i in range(1, len(parts)):
            outer = ".".join(parts[:i])
            self._add_def(parts[i - 1], F_NAMESPACE, node, ctx, register=False,
                          qualname=ctx.prefix + outer)
            self.namespaces.append(ctx.prefix + outer)
        # Tên là phần cuối (`B` của `A.B`): `_merge_namespaces` so `qualname` với
        # `<owner>.<name>` để gắn `prop` khi `A` là hàm.
        self._add_def(parts[-1], F_NAMESPACE, node, ctx, register=False, qualname=qual)
        self.namespaces.append(qual)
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
            wrapped = _wrapped_function(value)
            if wrapped is not None:
                self._wrapper(name, node, value, wrapped, ctx)
                return
            at_module = ctx.frames[-1] is self.module
            obj = _object_value(value)
            if at_module and obj is not None and node.child_by_field_name("type") is None and (
                    _has_members(obj)):
                self._object(name, node, obj, ctx)
                return
            if at_module and value.type == "assignment_expression" and self._assignment(
                    value, ctx, alias=(name, node)):
                return
        names: set[str] = set()
        _pattern_names(name_node, names)
        frame = ctx.frames[-1]
        frame.locals |= names
        if name_node.type != "identifier":
            self._pattern_defaults(name_node, ctx)
        typed: tuple[str, str] | None = None
        if name_node.type == "identifier":
            annotated = type_text(node.child_by_field_name("type"))
            typed = (annotated, VIA_ANNOTATION) if annotated else _assigned_type(value)
            frame.set_type(_text(name_node), typed)
        root = self._root(value, ctx) if typed is None else None
        for n in names:
            frame.set_origin(n, root)
        if value is not None:
            self._visit(value, ctx)

    def _pattern_defaults(self, pattern: ts.Node, ctx: _Ctx) -> None:
        """Giá trị mặc định trong mẫu destructuring (`const { h = defaultH, p = getPort() } =
        cfg`): biểu thức này chạy khi gán, nên lời gọi và tên trong đó vẫn được ghi."""
        stack = [pattern]
        while stack:
            n = stack.pop()
            if n.type in ("assignment_pattern", "object_assignment_pattern"):
                right = n.child_by_field_name("right")
                if right is not None:
                    self._visit(right, ctx)
                left = n.child_by_field_name("left")
                if left is not None:
                    stack.append(left)
            elif n.type in ("object_pattern", "array_pattern", "pair_pattern", "rest_pattern"):
                stack.extend(n.named_children)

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

    # --- giai đoạn 3 (T11): hàm bọc, object literal, CommonJS ------------------------------

    def _wrapper(self, name: str, decl: ts.Node, value: ts.Node,
                 wrapped: tuple[ts.Node, list[ts.Node]], ctx: _Ctx) -> None:
        """`const X = memo(() => ...)`: FUNCTION `X` có thân là hàm bên trong. Lời gọi tới hàm
        bọc (`memo`, `forwardRef`...) vẫn được ghi như lời gọi thường."""
        fn, calls = wrapped
        for call in calls:
            callee = call.child_by_field_name("function")
            path = _member_path(callee) if callee is not None else None
            self._record(call, CALL, path, path[-1] if path else "", ctx)
            args = call.child_by_field_name("arguments")
            for a in (args.named_children[1:] if args is not None else []):
                self._visit(a, ctx)  # mảng phụ thuộc của useCallback, hàm so sánh của memo
        qual = self._add_def(name, F_FUNCTION, decl, ctx)
        self._function(fn, ctx, qual)

    def _object(self, name: str, decl: ts.Node, obj: ts.Node, ctx: _Ctx, *,
                qualname: str | None = None, register: bool = True, depth: int = 0) -> str:
        """Object literal có thuộc tính là hàm: định nghĩa F_OBJECT `name` (không thành node) và
        FUNCTION `name.f` cho mỗi thuộc tính là hàm; object lồng tối đa 3 cấp."""
        qual = self._add_def(name, F_OBJECT, decl, ctx, register=register, qualname=qualname)
        d = self._def(qual)
        if d is None or d.form != F_OBJECT or d.line != _line(decl):
            self._visit(obj, ctx)
            return qual
        for c in obj.named_children:
            t = c.type
            # Bí danh (`{ f }`, `{ "/users": handleUsers }`) vẫn là một lần nhắc tới hàm: ghi
            # REF để hàm chỉ được dùng qua object (bảng route) không bị coi là code chết.
            if t == "shorthand_property_identifier":
                d.aliases.setdefault(_text(c), _text(c))
                self._reference_name(c, ctx)
            elif t == "method_definition":
                key = _member_name(c.child_by_field_name("name"))
                if key:
                    self._member_fn(qual, key, c, c, ctx)
                else:
                    self._function(c, replace(ctx, cls=None), None)
            elif t == "pair":
                key = _member_name(c.child_by_field_name("key"))
                v = _unparen(c.child_by_field_name("value"))
                if v is None:
                    continue
                if key is None:
                    self._visit(v, ctx)
                elif v.type in _FUNCTIONS:
                    self._member_fn(qual, key, c, v, ctx)
                elif v.type == "object" and depth < 2 and _has_members(v):
                    self._object(key, c, v, ctx, qualname=f"{qual}.{key}", register=False,
                                 depth=depth + 1)
                elif v.type == "identifier":
                    d.aliases.setdefault(key, _text(v))
                    self._reference(v, ctx)
                else:
                    self._visit(v, ctx)
            else:
                self._visit(c, ctx)
        return qual

    def _member_fn(self, owner: str, key: str, decl: ts.Node, fn: ts.Node, ctx: _Ctx, *,
                   form: str = F_FUNCTION, parent: str | None = None,
                   cls: str | None = None) -> str:
        """Hàm là thuộc tính của `owner` (object, hàm hoặc class): định nghĩa `owner.key`."""
        qual = f"{owner}.{key}"
        self._add_def(key, form, decl, replace(ctx, parent=parent), register=False,
                      qualname=qual, is_static=form == F_METHOD and cls is None)
        d = self._def(qual)
        if d is not None and d.line == _line(decl):
            d.prop = True
        if cls is None and fn.type != "arrow_function":
            # `obj.f = function () { this.g() }`: `this` thường là chính `obj` (ước lượng; sai
            # khi hàm được gọi với `call`/`apply` hoặc gán sang object khác).
            od = self._def(owner)
            cls = owner if od is not None and od.form == F_OBJECT else None
        self._function(fn, ctx, qual, cls=cls, is_method=cls is not None)
        return qual

    def _assignment(self, node: ts.Node, ctx: _Ctx,
                    alias: tuple[str, ts.Node] | None = None) -> bool:
        """Phép gán cấp module tạo định nghĩa hoặc export (T11 c, d). Trả False nếu không phải
        dạng nào dưới đây, để duyệt như biểu thức thường:
        - `module.exports = X`, `exports = module.exports = X`, `export = X`;
        - `exports.f = ...`, `module.exports.f = ...`;
        - `X.f = function` với X là hàm, class hoặc biến cấp module: FUNCTION `X.f`;
        - `X.prototype.m = function` với X là hàm hoặc class: METHOD `X.m`.
        `alias`: tên và declarator khi phép gán là giá trị của `var app = module.exports = {}`.
        """
        if ctx.frames[-1] is not self.module:
            return False
        targets: list[tuple[str, ...]] = []
        value: ts.Node | None = node
        while value is not None and value.type == "assignment_expression":
            left = value.child_by_field_name("left")
            path = _member_path(left) if left is not None else None
            if path is None:
                return False
            targets.append(path)
            value = _unparen(value.child_by_field_name("right"))
        if value is None or not targets:
            return False
        if any(p in (("module", "exports"), ("exports",)) for p in targets):
            self._module_export(value, node, ctx, alias)
            return True
        if alias is not None or len(targets) != 1:
            return False
        path = targets[0]
        if path[0] == "exports" and len(path) == 2 or path[:2] == ("module", "exports") and (
                len(path) == 3):
            self._named_export(path[-1], value, node, ctx)
            return True
        if value.type not in _FUNCTIONS or path[0] in _NOT_OWNERS:
            return False
        if len(path) == 2:
            owner = self._owner(path[0], node, ctx)
            if owner is None:
                return False
            od = self._def(owner)
            parent = owner if od is not None and od.form in (F_FUNCTION, F_CLASS) else None
            self._member_fn(owner, path[1], node, value, ctx, parent=parent)
            return True
        if len(path) == 3 and path[1] == "prototype":
            owner = self.module.defs.get(path[0])
            od = self._def(owner) if owner is not None else None
            if owner is None or od is None or od.form not in (F_FUNCTION, F_CLASS):
                return False
            self._member_fn(owner, path[2], node, value, ctx, form=F_METHOD, parent=owner,
                            cls=owner)
            return True
        return False

    def _owner(self, name: str, node: ts.Node, ctx: _Ctx) -> str | None:
        """Định nghĩa cấp module nhận thuộc tính `name.f = function`. Biến cấp module chưa là
        định nghĩa (`var res = Object.create(...)`) được đổi thành F_OBJECT."""
        qual = self.module.defs.get(name)
        if qual is not None:
            d = self._def(qual)
            return qual if d is not None and d.form in (F_FUNCTION, F_CLASS, F_OBJECT) else None
        if name not in self.module.locals or name in self.module.types:
            return None
        return self._add_def(name, F_OBJECT, node, ctx)

    def _module_export(self, value: ts.Node, node: ts.Node, ctx: _Ctx,
                       alias: tuple[str, ts.Node] | None) -> None:
        """`module.exports = <value>` (gồm `var app = module.exports = <value>`)."""
        spec = _require_specifier(value)
        if spec is not None:
            self.out.imports.append(TsImport(spec, REQUIRE, _line(value)))
            self.out.exports.append(TsExport(MODULE_EXPORTS, specifier=spec,
                                             imported=NAMESPACE))
            if alias is not None:
                self.module.locals.add(alias[0])
            return
        local: str | None = None
        if value.type == "identifier":
            local = _text(value)
            if alias is not None:
                self.module.locals.add(alias[0])
        elif value.type in _FUNCTIONS:
            local = alias[0] if alias is not None else (
                _text(value.child_by_field_name("name")) or MODULE_EXPORTS)
            qual = self._add_def(local, F_FUNCTION, alias[1] if alias else value, ctx)
            self._function(value, ctx, qual)
        elif value.type == "class":
            local = alias[0] if alias is not None else (
                _text(value.child_by_field_name("name")) or MODULE_EXPORTS)
            self._class(value, ctx, local, [])
        elif value.type == "object":
            local = alias[0] if alias is not None else MODULE_EXPORTS
            self._object(local, alias[1] if alias else node, value, ctx)
        else:
            if alias is not None:
                self.module.locals.add(alias[0])
                local = alias[0]
            self._visit(value, ctx)
        self.out.exports.append(TsExport(MODULE_EXPORTS, local=local))

    def _named_export(self, name: str, value: ts.Node, node: ts.Node, ctx: _Ctx) -> None:
        """`exports.f = <value>`, `module.exports.f = <value>`."""
        spec = _require_specifier(value)
        if spec is not None:
            self.out.imports.append(TsImport(spec, REQUIRE, _line(value)))
            self.out.exports.append(TsExport(name, specifier=spec, imported=NAMESPACE))
            return
        local: str | None = None
        qual = f"exports.{name}"
        if value.type == "identifier":
            local = _text(value)
        elif value.type in _FUNCTIONS:
            self._add_def(name, F_FUNCTION, node, ctx, register=False, qualname=qual)
            self.module.defs.setdefault(qual, qual)
            self._function(value, ctx, qual)
            local = qual
        elif value.type == "object" and _has_members(value):
            self._object(name, node, value, ctx, qualname=qual, register=False)
            self.module.defs.setdefault(qual, qual)
            local = qual
        else:
            self._visit(value, ctx)
        self.out.exports.append(TsExport(name, local=local))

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
            decl_type = declaration.type in ("interface_declaration", "type_alias_declaration")
            for name in self._declared(declaration, ctx, decorators):
                exports.append(TsExport(DEFAULT if is_default else name, local=name,
                                        type_only=decl_type))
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
                            exports.append(TsExport(exported, specifier=spec, imported=name,
                                                    type_only=_type_only(node, s)))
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
                            exports.append(TsExport(exported, local=name,
                                                    type_only=_type_only(node, s)))
            elif any(c.type == "=" for c in node.children) and node.named_children:
                # `export = X` của TS: giống `module.exports = X` (T11), kể cả object
                # (`export = { parse, format }`) và `export = require("./core")`.
                target = _unparen(node.named_children[-1])
                if target is not None and ctx.frames[-1] is self.module:
                    self._module_export(target, node, ctx, None)
                else:
                    self._children(node, ctx)
            else:  # dạng khác: chỉ lấy lời gọi bên trong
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
        wrapped = _wrapped_function(value)
        if wrapped is not None:
            # `export default memo(() => ...)`: như `const X = memo(...)`, hàm bên trong là
            # node; tên là tên của hàm bên trong nếu có, không thì `default`.
            name = _text(wrapped[0].child_by_field_name("name")) or DEFAULT
            self._wrapper(name, value, value, wrapped, ctx)
            return name
        self._visit(value, ctx)
        return None

    # --- lời gọi ---------------------------------------------------------------------------

    def _call(self, node: ts.Node, ctx: _Ctx) -> None:
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if fn is None:
            self._children(node, ctx)
            return
        fn = _unwrap_generic_callee(node, fn)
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
            # Trong bài test, `before()`/`after()` không thành node hook: có thể là hàm thường
            # cùng tên, hoặc hook của riêng bài test đó (node:test `after(() => ...)`). Cả hai
            # trường hợp, lời gọi trong callback được tính cho chính bài test.
            if tc is not None and not (tc.kind == HOOK and ctx.in_test):
                self._chained_args(fn, ctx)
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
                recv = _assigned_type(obj) if obj is not None else None
                root = self._root(obj, ctx) if recv is None else None
                self._record(node, CALL, None, _text(prop), ctx, recv, root)
                self._visit(fn, ctx)
        if args is not None:
            self._visit(args, ctx)  # tên trong đối số thành REF qua `_visit`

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
            # Giá trị `{...}` của thuộc tính: tên trong đó thành REF qua `_visit`. Tên thuộc
            # tính (`onClick`) là property_identifier nên không bị ghi.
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
                return
            # `beforeEach(resetDb)`: hook chạy hàm được truyền vào, tức là hook gọi nó.
            args = node.child_by_field_name("arguments")
            first = next((a for a in (args.named_children if args else []) if
                          a.type != "comment"), None)
            if first is None:
                return
            path = _member_path(first)
            if path:
                self._record(first, CALL, path, path[-1], replace(ctx, scope=qual))
            else:
                # `beforeEach(createFixture(db))`: lời gọi factory chạy khi đăng ký hook.
                self._visit(first, replace(ctx, scope=qual))

    def _chained_args(self, fn: ts.Node, ctx: _Ctx) -> None:
        """Đối số của các lời gọi trong phần được gọi: `it.each(getCases())(...)`,
        `describe.each(rows)(...)`. Chúng chạy khi nạp file test, nên vẫn là lời gọi thật."""
        cur: ts.Node | None = fn
        while cur is not None and cur.type in ("call_expression", "member_expression"):
            if cur.type == "call_expression":
                args = cur.child_by_field_name("arguments")
                if args is not None:
                    self._visit(args, ctx)
                cur = cur.child_by_field_name("function")
            else:
                cur = cur.child_by_field_name("object")

    def _unique(self, qual: str) -> str:
        if qual not in self.quals:
            return qual
        n = 2
        while f"{qual} #{n}" in self.quals:
            n += 1
        return f"{qual} #{n}"


def _type_only(statement: ts.Node, specifier: ts.Node) -> bool:
    """`export type { Foo }` hoặc `export { type Foo }`."""
    return any(c.type == "type" for c in (*statement.children, *specifier.children))


def _clean(title: str) -> str:
    """Tiêu đề trong qualname: bỏ `::` (dấu phân cách file và tên trong ID node)."""
    return " ".join(title.replace("::", ":").split())


# Hàm bọc một component hoặc callback mà không đổi ý nghĩa của nó (T11 a, trả lời T8). Gọi
# trực tiếp (`memo(...)`) hoặc qua `React.` (`React.forwardRef(...)`).
_WRAPPERS = frozenset({"memo", "forwardRef", "observer", "useCallback"})
_MAX_WRAP_DEPTH = 3
# Tên không nhận thuộc tính kiểu `X.f = function` (T11 d).
_NOT_OWNERS = frozenset({"module", "exports", "this", "window", "global", "globalThis", "self",
                         "document", "process", "console"})


def _unparen(node: ts.Node | None) -> ts.Node | None:
    while node is not None and node.type == "parenthesized_expression" and node.named_children:
        node = node.named_children[0]
    return node


def _wrapped_function(value: ts.Node) -> tuple[ts.Node, list[ts.Node]] | None:
    """`memo(() => ...)`, `React.memo(forwardRef(function X() {}))`: (hàm bên trong, các lời
    gọi hàm bọc từ ngoài vào trong). None nếu không phải dạng này."""
    calls: list[ts.Node] = []
    node: ts.Node | None = value
    while node is not None and node.type == "call_expression" and len(calls) < _MAX_WRAP_DEPTH:
        fn = node.child_by_field_name("function")
        path = _member_path(_unwrap_generic_callee(node, fn)) if fn is not None else None
        if path is None or path[-1] not in _WRAPPERS or (len(path) > 1 and path != (
                "React", path[-1])):
            return None
        calls.append(node)
        args = node.child_by_field_name("arguments")
        node = _unparen(next((a for a in args.named_children if a.type != "comment"), None)
                        if args is not None else None)
        if node is not None and node.type in _FUNCTIONS:
            return node, calls
    return None


def _object_value(value: ts.Node) -> ts.Node | None:
    """Object literal được gán, kể cả `{...} as const` và `{...} satisfies T`."""
    node = _unparen(value)
    if node is not None and node.type in ("as_expression", "satisfies_expression"):
        # `as const`: chữ `const` là token không có tên, nên chỉ còn một con có tên.
        is_const = node.type == "as_expression" and any(c.type == "const" for c in node.children)
        if node.type == "as_expression" and not is_const:
            return None
        node = _unparen(node.named_children[0]) if node.named_children else None
    return node if node is not None and node.type == "object" else None


def _has_members(obj: ts.Node, depth: int = 0) -> bool:
    """Object có thuộc tính là hàm, là tên (`{ f }`, `{ get: getUser }`) hoặc object lồng có
    các thuộc tính đó. Object chỉ chứa dữ liệu thì không thành F_OBJECT."""
    for c in obj.named_children:
        if c.type in ("method_definition", "shorthand_property_identifier"):
            return True
        if c.type == "pair":
            v = _unparen(c.child_by_field_name("value"))
            if v is None:
                continue
            if v.type in _FUNCTIONS or v.type == "identifier":
                return True
            if v.type == "object" and depth < 2 and _has_members(v, depth + 1):
                return True
    return False


def _unwrap_generic_callee(call: ts.Node, fn: ts.Node) -> ts.Node:
    """Grammar TS parse `await a.m<T>()` và `!a.m<T>()` thành lời gọi có `function` là cả
    `await a.m` hoặc `!a.m` (tìm ra khi chấm tập kiểm tra lần 1). Toán tử thật ra áp lên kết quả
    lời gọi, nên bỏ nó đi để lấy biểu thức được gọi."""
    if call.child_by_field_name("type_arguments") is None:
        return fn
    while fn.type in ("await_expression", "unary_expression"):
        inner = (fn.child_by_field_name("argument") if fn.type == "unary_expression"
                 else (fn.named_children[0] if fn.named_children else None))
        if inner is None:
            break
        fn = inner
    return fn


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
