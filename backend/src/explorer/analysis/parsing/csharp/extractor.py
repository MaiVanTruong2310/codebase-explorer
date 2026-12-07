"""Trích xuất type, method, lời gọi và `using` từ cây tree-sitter của một file C#.

Đầu ra dùng model của Java (xem `model.py`), để resolver dùng chung được. Quy tắc:
- Lời gọi trong lambda, anonymous method được tính cho method bao quanh. Local function là node
  riêng (FUNCTION), con của method chứa nó.
- Lời gọi trong giá trị khởi tạo field, auto-property được tính cho type.
- Property, indexer, event có thân là một node METHOD gộp mọi accessor (quyết định C2).
- `nameof(x)` không phải lời gọi.
- Kiểu từ khoá được chuẩn hoá cho việc chọn overload (`string` -> `String`, `bool` ->
  `boolean`, `object` -> `Object`), nhưng qualname giữ cách viết gốc (`Find(string)`).
- `async Task<T>` / `ValueTask<T>`: kiểu trả về ghi là `T`, vì lời gọi hầu như luôn được
  `await` (giới hạn: `var t = M();` không `await` cũng được coi là `T`).
"""

from __future__ import annotations

import re
from dataclasses import replace

import tree_sitter as ts

from ..java.model import (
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
from .model import MAIN_NAME, PROGRAM, STATIC_CONSTRUCTOR_NAME, CsFile

ANNOTATION = "annotation"
ASSIGNED = "assigned"

_TYPE_DECLS = {
    "class_declaration": "class",
    "struct_declaration": "struct",
    "record_declaration": "record",
    "record_struct_declaration": "record",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
}
# Kiểu từ khoá và tên BCL tương đương -> tên dùng khi resolve và chọn overload (khớp bảng kiểu
# final/đóng hộp của resolver): `string`/`String`/`System.String` -> `String`, `Int32` -> `int`.
_KEYWORD_TYPES = {
    "string": "String", "object": "Object", "bool": "boolean",
    "Int32": "int", "Int64": "long", "Int16": "short", "Byte": "byte", "SByte": "sbyte",
    "UInt32": "uint", "UInt64": "ulong", "UInt16": "ushort", "Single": "float",
    "Double": "double", "Decimal": "decimal", "Char": "char", "Boolean": "boolean",
    "IntPtr": "nint", "UIntPtr": "nuint",
}
_PREPROC = frozenset({"preproc_if", "preproc_elif", "preproc_else", "preproc_region"})
_COMMENTS = frozenset({"comment"})
_GENERIC = re.compile(r"<[^<>]*>")
_LITERALS = {
    "string_literal": "String", "verbatim_string_literal": "String",
    "raw_string_literal": "String", "interpolated_string_expression": "String",
    "character_literal": "char", "boolean_literal": "boolean", "null_literal": "null",
}
_IDENTIFIER = re.compile(r"^@?[A-Za-z_][A-Za-z0-9_]*$")


def _text(node: ts.Node | None, data: bytes) -> str:
    if node is None:
        return ""
    return data[node.start_byte:node.end_byte].decode("utf-8", "replace")


def erase(type_text: str) -> str:
    """Bỏ generic, `?`, `global::` và khoảng trắng: `List<Order>?` -> `List`,
    `global::System.IO.File` -> `System.IO.File`. Tuple, con trỏ, kiểu hàm -> ""."""
    text = type_text.replace("global::", "")
    while True:
        stripped = _GENERIC.sub("", text)
        if stripped == text:
            break
        text = stripped
    text = re.sub(r"\s+", "", text).replace("?", "").replace("!", "")
    # Tuple, con trỏ, con trỏ hàm `delegate*<...>`: không phải tên kiểu. Chỉ so `delegate` ở
    # đầu, để tên chứa chữ đó (`custom_delegate`, `MyApp.delegates`) không bị xoá.
    if not text or text.startswith("(") or "*" in text or re.match(r"delegate\b", text):
        return ""
    return text


def type_key(type_text: str) -> str:
    """Tên kiểu dùng để tra index: như `erase` nhưng giữ số tham số generic theo quy ước
    metadata .NET, để `Result` và `Result<T>` là hai kiểu: `List<Order>` -> ``List`1``,
    `Dictionary<string, List<int>>` -> ``Dictionary`2``. Đã chuẩn hoá tên từ khoá."""
    text = type_text.replace("global::", "")
    out: list[str] = []
    depth = 0
    commas = 0
    for ch in text:
        if ch == "<":
            if depth == 0:
                commas = 0
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                out.append(f"`{commas + 1}")
        elif depth == 0:
            out.append(ch)
        elif ch == "," and depth == 1:
            commas += 1
    return normalize(erase("".join(out)))


def type_arguments(type_text: str) -> tuple[str, ...]:
    """Tham số generic cấp đầu, đã `erase`: `Dictionary<string, List<Pet>>` ->
    ("string", "List")."""
    start = type_text.find("<")
    if start < 0:
        return ()
    depth = 0
    parts: list[str] = []
    current: list[str] = []
    for ch in type_text[start + 1:]:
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
    return tuple(type_key(p) for p in parts)


def normalize(type_name: str) -> str:
    """Tên kiểu dùng để resolve và chọn overload: từ khoá và tên BCL tương đương được đổi
    (`string` -> `String`, `System.Int32` -> `int`)."""
    base, sep, dims = type_name.partition("[")
    short = base.removeprefix("System.")
    if short in _KEYWORD_TYPES and (short == base or "." not in short):
        base = _KEYWORD_TYPES[short]
    return base + (sep + dims if sep else "")


def short_type(type_text: str) -> str:
    """Kiểu trong qualname: bỏ namespace và generic, giữ cách viết (`string`, `List[]`)."""
    erased = erase(type_text) or "?"
    base, sep, dims = erased.partition("[")
    return base.rsplit(".", 1)[-1] + (sep + dims if sep else "")


def _modifiers(node: ts.Node, data: bytes) -> set[str]:
    return {_text(c, data) for c in node.children if c.type == "modifier"}


def _attributes(node: ts.Node, data: bytes) -> list[str]:
    """Tên attribute: `[HttpGet("x"), Authorize]` -> ["HttpGet", "Authorize"]."""
    out: list[str] = []
    for child in node.children:
        if child.type != "attribute_list":
            continue
        for attr in child.named_children:
            if attr.type == "attribute":
                name = erase(_text(attr.child_by_field_name("name"), data))
                if name:
                    out.append(name)
    return out


def _value_of(declarator: ts.Node) -> ts.Node | None:
    """Giá trị khởi tạo của `variable_declarator` (con có tên sau dấu `=`). Bỏ chú thích:
    `var x /* a */ = F();`."""
    name = declarator.child_by_field_name("name")
    for c in declarator.named_children:
        if name is not None and c.id == name.id:
            continue
        if c.type in ("bracketed_argument_list", "tuple_pattern") or c.type in _COMMENTS:
            continue
        return c
    return None


def _flat(node: ts.Node) -> list[ts.Node]:
    """Con của node, trải phẳng các khối `#if`/`#elif`/`#else`/`#region`: chỉ thị tiền xử lý
    không tạo phạm vi mới, nên `using` hay top-level statement trong đó vẫn thuộc phạm vi
    ngoài."""
    out: list[ts.Node] = []
    stack = list(reversed(node.named_children))
    while stack:
        c = stack.pop()
        if c.type in _PREPROC:
            stack.extend(reversed(c.named_children))
        else:
            out.append(c)
    return out


def _arg_exprs(args: ts.Node | None) -> list[ts.Node | None]:
    """Biểu thức của từng đối số (bỏ tên đối số `y: 2` và `ref`/`out`). Đối số `out var x`
    (declaration_expression) cho None."""
    if args is None:
        return []
    out: list[ts.Node | None] = []
    for a in args.named_children:
        if a.type != "argument":
            continue
        name = a.child_by_field_name("name")
        value = [c for c in a.named_children if (name is None or c.id != name.id)
                 and c.type not in _COMMENTS]
        out.append(value[-1] if value and value[-1].type != "declaration_expression" else None)
    return out


def _count_lines(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


class _Extractor:
    def __init__(self, rel_path: str, data: bytes, root: ts.Node) -> None:
        self.data = data
        self.rel_path = rel_path
        self.out = CsFile(rel_path=rel_path, lines=_count_lines(data),
                          has_error=root.has_error)
        self.unit = self._new_unit("", [], {}, [])
        self._init_block = False
        self._defaults = 0  # số tham số có giá trị mặc định của danh sách vừa đọc
        # Metadata theo qualname ghi kèm chỉ số unit (namespace) rồi mới gộp ra `CsFile` sau
        # `_separate_namespaces`: hai namespace có cùng qualname (`V1.User.Get` và
        # `V2.User.Get` đều là `User.Get`) thì không ghi đè hay dịch nhầm của nhau.
        self._sets: dict[str, set[tuple[int, str]]] = {
            a: set() for a in ("function_nodes", "overrides", "hides", "properties", "partials")}
        self._maps: dict[str, dict[tuple[int, str], str]] = {
            a: {} for a in ("parents", "extensions", "explicit")}

    def _unit_index(self) -> int:
        return next(i for i, u in enumerate(self.out.units) if u is self.unit)

    def _mark(self, attr: str, qualname: str) -> None:
        self._sets[attr].add((self._unit_index(), qualname))

    def _map(self, attr: str, qualname: str, value: str) -> None:
        self._maps[attr][(self._unit_index(), qualname)] = value

    def _new_unit(self, namespace: str, usings: list[str], aliases: dict[str, str],
                  static_usings: list[str]) -> JavaFile:
        unit = JavaFile(rel_path=self.rel_path, package=namespace, lines=self.out.lines,
                        has_error=self.out.has_error)
        # Namespace cha đứng trước `using` (C# tìm theo từng tầng namespace trước).
        parts = namespace.split(".") if namespace else []
        unit.star_imports = [".".join(parts[:i]) for i in range(len(parts) - 1, 0, -1)]
        unit.star_imports += [u for u in usings if u not in unit.star_imports]
        unit.imports = dict(aliases)
        unit.static_star_imports = list(static_usings)
        self.out.units.append(unit)
        return unit

    # --- cấp file và namespace ---

    def run(self, root: ts.Node) -> CsFile:
        self._members(root, "", [], {}, [])
        self._separate_namespaces()
        return self.out  # unit rỗng (không type) vô hại; giữ để chỉ số trong `accesses` đúng

    def _separate_namespaces(self) -> None:
        """Hai namespace trong cùng một file có type trùng tên (`namespace V1 { class User }`,
        `namespace V2 { class User }`): ID node `<file>::<qualname>` sẽ trùng. Với unit sau,
        đưa đoạn cuối của namespace vào qualname (`V2.User`) và bớt nó khỏi `package`, nên
        tên đầy đủ (`package.qualname`) không đổi còn ID thì khác."""
        used: set[str] = set()
        prefix: dict[int, str] = {}  # chỉ số unit -> đoạn namespace đã đưa vào qualname
        for index, unit in enumerate(self.out.units):
            names = {t.qualname for t in unit.types}
            if not names & used or not unit.package:
                used |= names
                continue
            parent, _, last = unit.package.rpartition(".")
            old = unit.package
            unit.package = parent
            unit.star_imports.insert(0, old)
            prefix[index] = last

            def shift(q: str, last: str = last) -> str:
                return f"{last}.{q}"

            for t in unit.types:
                t.qualname = shift(t.qualname)
                t.outer = shift(t.outer) if t.outer else None
            for m in unit.methods:
                m.qualname, m.owner = shift(m.qualname), shift(m.owner)
            unit.calls = [replace(c, scope=shift(c.scope)) for c in unit.calls]
            unit.refs = [replace(r, scope=shift(r.scope)) for r in unit.refs]
            self.out.accesses = [(i, replace(c, scope=shift(c.scope)) if i == index else c)
                                 for i, c in self.out.accesses]
            used |= {t.qualname for t in unit.types}

        def fix(i: int, q: str) -> str:
            return f"{prefix[i]}.{q}" if i in prefix else q

        out = self.out
        for attr, entries in self._sets.items():
            setattr(out, attr, {fix(i, q) for i, q in entries})
        for attr, mapping in self._maps.items():
            # Giá trị của `parents` là qualname cùng unit; của `extensions`/`explicit` là kiểu.
            setattr(out, attr, {fix(i, q): (fix(i, v) if attr == "parents" else v)
                                for (i, q), v in mapping.items()})

    def _members(self, node: ts.Node, namespace: str, usings: list[str],
                 aliases: dict[str, str], static_usings: list[str]) -> None:
        """Duyệt thân của compilation unit hoặc namespace: `using`, namespace con, type,
        top-level statements."""
        usings, aliases, static_usings = list(usings), dict(aliases), list(static_usings)
        unit = self.unit
        globals_: list[ts.Node] = []
        for child in _flat(node):
            kind = child.type
            if kind == "using_directive":
                self._using(child, usings, aliases, static_usings)
                unit.star_imports += [u for u in usings if u not in unit.star_imports]
                unit.imports.update(aliases)
                unit.static_star_imports += [s for s in static_usings
                                             if s not in unit.static_star_imports]
            elif kind == "file_scoped_namespace_declaration":
                # Không bọc các khai báo sau nó: đổi unit cho phần còn lại của file.
                ns = erase(_text(child.child_by_field_name("name"), self.data))
                full = f"{namespace}.{ns}" if namespace and ns else ns or namespace
                unit = self.unit = self._new_unit(full, usings, aliases, static_usings)
                self._members(child, full, usings, aliases, static_usings)
            elif kind == "namespace_declaration":
                ns = erase(_text(child.child_by_field_name("name"), self.data))
                full = f"{namespace}.{ns}" if namespace and ns else ns or namespace
                saved = self.unit
                self.unit = self._new_unit(full, usings, aliases, static_usings)
                body = child.child_by_field_name("body")
                if body is not None:
                    self._members(body, full, usings, aliases, static_usings)
                self.unit = saved
            elif kind in _TYPE_DECLS:
                self._type(child, None, frozenset())
            elif kind == "global_statement" or (kind.endswith("_statement") and not namespace):
                # Trong `#if` ở cấp file, câu lệnh top-level không được bọc `global_statement`.
                globals_.append(child)
            elif kind == "declaration_list":
                self._members(child, namespace, usings, aliases, static_usings)
        if globals_:
            self._top_level(globals_)

    def _using(self, node: ts.Node, usings: list[str], aliases: dict[str, str],
               static_usings: list[str]) -> None:
        tokens = {c.type for c in node.children if not c.is_named}
        alias = node.child_by_field_name("name")
        target = next((c for c in node.named_children
                       if (alias is None or c.id != alias.id) and c.type not in _COMMENTS),
                      None)
        full = erase(_text(target, self.data))
        if not full:
            return
        is_global = "global" in tokens
        if alias is not None:
            name = _text(alias, self.data)
            (self.out.global_aliases if is_global else aliases)[name] = full
        elif "static" in tokens:
            (self.out.global_static_usings if is_global else static_usings).append(full)
        else:
            (self.out.global_usings if is_global else usings).append(full)

    def _top_level(self, statements: list[ts.Node]) -> None:
        """Top-level statements: compiler sinh class `Program` có method `<Main>$`; local
        function khai báo ở đó là method static của `Program`."""
        unit = self.unit
        jt = next((t for t in unit.types if t.qualname == PROGRAM), None)
        if jt is None:
            jt = JavaType(qualname=PROGRAM, name=PROGRAM, kind="class",
                          line=statements[0].start_point[0] + 1,
                          end_line=statements[-1].end_point[0] + 1, outer=None)
            unit.types.append(jt)
            self._mark("partials", PROGRAM)
        main = JavaMethod(qualname=f"{PROGRAM}.{MAIN_NAME}()", name=MAIN_NAME, owner=PROGRAM,
                          line=statements[0].start_point[0] + 1,
                          end_line=statements[-1].end_point[0] + 1, is_static=True)
        main.locals["args"] = Local("String[]", ANNOTATION)
        unit.methods.append(main)
        for st in statements:
            fn = st if st.type == "local_function_statement" else next(
                (c for c in st.named_children if c.type == "local_function_statement"), None)
            if fn is not None:
                self._method(fn, jt, is_static=True)
            else:
                self._walk(st, main.qualname, main.locals, jt, main)

    # --- type ---

    def _type(self, node: ts.Node, outer: str | None, outer_params: frozenset[str]) -> None:
        name = _text(node.child_by_field_name("name"), self.data)
        if not name:
            return
        own_params = self._type_param_list(node)
        if own_params:  # `Result<T>` là kiểu khác `Result`: ``Result`1`` (metadata .NET)
            name = f"{name}`{len(own_params)}"
        qualname = f"{outer}.{name}" if outer else name
        type_params = outer_params | frozenset(own_params)
        kind = _TYPE_DECLS[node.type]
        if node.type == "record_declaration" and any(c.type == "struct" for c in node.children):
            kind = "record"
        jt = JavaType(qualname=qualname, name=name, kind=kind,
                      line=node.start_point[0] + 1, end_line=node.end_point[0] + 1,
                      outer=outer, annotations=_attributes(node, self.data),
                      type_params=type_params)
        if "partial" in _modifiers(node, self.data):
            self._mark("partials", qualname)
        self.unit.types.append(jt)
        # Primary constructor (`class S(IRepo repo)`, record vị trí): tham số dùng được trong
        # mọi thành viên, nên ghi như field (với record chúng còn là property); constructor là
        # một node, để `new S(r)` và `: this(r)` của constructor khác nối được tới nó.
        params = node.child_by_field_name("parameters") or next(
            (c for c in node.named_children if c.type == "parameter_list"), None)
        primary: JavaMethod | None = None
        if params is not None:
            shown, keys, named = self._params(params, type_params)
            for pname, local in named:
                jt.fields.setdefault(pname, local.type)
                jt.field_args.setdefault(pname, local.args)
            primary = JavaMethod(
                qualname=f"{qualname}.{CONSTRUCTOR_NAME}({','.join(shown)})",
                name=CONSTRUCTOR_NAME, owner=qualname, line=node.start_point[0] + 1,
                end_line=params.end_point[0] + 1, params=keys,
                varargs=bool(keys) and keys[-1].endswith("..."), is_constructor=True,
                locals=dict(named), type_params=type_params)
            if self._defaults:
                primary.min_params = len(keys) - self._defaults
            self.unit.methods.append(primary)
        # `class A : B, I`: chưa biết B là class hay interface; mọi tên vào `interfaces`,
        # `languages/csharp.py` chọn lớp cha sau khi có index (C# không có `extends`).
        for child in node.children:
            if child.type == "base_list":
                for t in child.named_children:
                    if t.type in _COMMENTS:
                        continue
                    target = t
                    if t.type == "primary_constructor_base_type":  # `: Base(x)`
                        target = t.named_children[0] if t.named_children else t
                    base = type_key(_text(target, self.data))
                    if base:
                        jt.interfaces.append(base)
                        jt.super_args[base] = self._args(target, type_params)
                    if t.type == "primary_constructor_base_type":
                        self._primary_base(t.child_by_field_name("arguments") or next(
                            (c for c in t.named_children if c.type == "argument_list"), None),
                            t, qualname, primary, jt)
                    elif t.type == "argument_list":  # `: Base(x)` khi grammar không bọc nút
                        self._primary_base(t, t, qualname, primary, jt)
        body = node.child_by_field_name("body")
        if body is not None:
            self._type_body(body, jt)

    def _primary_base(self, args: ts.Node | None, t: ts.Node, qualname: str,
                      primary: JavaMethod | None, jt: JavaType) -> None:
        """`class D(int x) : Base(x)`: lời gọi constructor lớp cha từ primary constructor."""
        exprs = _arg_exprs(args)
        scope = primary.qualname if primary is not None else qualname
        locals_ = primary.locals if primary is not None else {}
        self.unit.calls.append(JavaCall(
            scope, t.start_point[0] + 1, SUPER_CONSTRUCTOR, CONSTRUCTOR_NAME, None, len(exprs),
            tuple(self._expr(a) for a in exprs)))
        self._walk(args, scope, locals_, jt, primary)

    def _type_param_list(self, node: ts.Node) -> list[str]:
        params = next((c for c in node.named_children if c.type == "type_parameter_list"), None)
        if params is None:
            return []
        names: list[str] = []
        for p in params.named_children:
            ident = p.child_by_field_name("name") or next(
                (c for c in p.named_children if c.type == "identifier"), None)
            if ident is not None:
                names.append(_text(ident, self.data))
        return names

    def _type_params(self, node: ts.Node) -> frozenset[str]:
        return frozenset(self._type_param_list(node))

    def _type_body(self, body: ts.Node, jt: JavaType) -> None:
        for member in body.named_children:
            kind = member.type
            if kind in _TYPE_DECLS:
                self._type(member, jt.qualname, jt.type_params)
            elif kind in ("method_declaration", "constructor_declaration",
                          "destructor_declaration", "operator_declaration",
                          "conversion_operator_declaration"):
                self._method(member, jt)
            elif kind in ("field_declaration", "event_field_declaration"):
                decl = next((c for c in member.named_children
                             if c.type == "variable_declaration"), None)
                if decl is not None:
                    self._field(decl, jt)
            elif kind in ("property_declaration", "indexer_declaration", "event_declaration"):
                self._property(member, jt)
            elif kind == "enum_member_declaration":
                cname = _text(member.child_by_field_name("name"), self.data)
                if cname:
                    jt.fields[cname] = jt.name
                    jt.field_args[cname] = ()
            elif kind in _PREPROC:
                self._type_body(member, jt)

    def _field(self, decl: ts.Node, jt: JavaType) -> None:
        tnode = decl.child_by_field_name("type")
        flocal = self._local(tnode, jt.type_params)
        for d in decl.named_children:
            if d.type != "variable_declarator":
                continue
            fname = _text(d.child_by_field_name("name"), self.data)
            if fname:
                jt.fields[fname] = flocal.type
                jt.field_args[fname] = flocal.args
            value = _value_of(d)
            if value is not None:
                self._initializer(value, tnode, jt.qualname, {}, jt, None)

    def _property(self, node: ts.Node, jt: JavaType) -> None:
        """Property, indexer, event. Có thân (accessor có body, `=> expr`) thì thành một node
        METHOD; auto-property chỉ ghi kiểu như field."""
        tnode = node.child_by_field_name("type")
        ptype = self._local(tnode, jt.type_params)
        is_indexer = node.type == "indexer_declaration"
        name = "this" if is_indexer else _text(node.child_by_field_name("name"), self.data)
        if not name:
            return
        iface = self._explicit_interface(node)
        if iface:  # `int IFoo.Count { get ... }`: không gọi được qua kiểu của class
            name = f"{iface}.{name}"
        elif not is_indexer:
            jt.fields[name] = ptype.type
            jt.field_args[name] = ptype.args
        accessors = node.child_by_field_name("accessors")
        bodies = [a.child_by_field_name("body") for a in (
            accessors.named_children if accessors is not None else [])
            if a.type == "accessor_declaration"]
        bodies = [b for b in bodies if b is not None]
        arrow = node.child_by_field_name("value")
        if arrow is not None and arrow.type == "arrow_expression_clause":
            bodies.append(arrow)
        elif arrow is not None:  # `{ get; set; } = value`: khởi tạo, tính cho type
            self._initializer(arrow, tnode, jt.qualname, {}, jt, None)
        if not bodies:
            return
        keys: list[str] = []
        locals_: dict[str, Local] = {"value": ptype}
        if is_indexer:
            plist = node.child_by_field_name("parameters")
            shown, keys, named = self._params(plist, jt.type_params)
            locals_.update(dict(named))
            qualname = f"{jt.qualname}.{name}[{','.join(shown)}]"
        else:
            qualname = f"{jt.qualname}.{name}"
        mods = _modifiers(node, self.data)
        if iface:
            self._map("explicit", qualname, iface)
        method = JavaMethod(qualname=qualname, name=name, owner=jt.qualname,
                            line=node.start_point[0] + 1, end_line=node.end_point[0] + 1,
                            params=keys,
                            return_type=ptype.type, return_args=ptype.args,
                            is_static="static" in mods,
                            is_private=self._is_private(mods, jt) and not iface,
                            annotations=_attributes(node, self.data), locals=locals_,
                            type_params=jt.type_params)
        self._flags(method, mods)
        self.unit.methods.append(method)
        self._mark("properties", qualname)
        for b in bodies:
            self._walk(b, qualname, locals_, jt, method)

    def _is_private(self, mods: set[str], jt: JavaType) -> bool:
        """Thành viên không ghi mức truy cập của class/struct/record là private; của interface
        là public."""
        if "private" in mods:
            return True
        if jt.kind == "interface":
            return False
        return not mods & {"public", "protected", "internal"}

    def _flags(self, method: JavaMethod, mods: set[str]) -> None:
        if "override" in mods:
            self._mark("overrides", method.qualname)
        if "new" in mods:
            self._mark("hides", method.qualname)

    # --- method ---

    def _params(self, plist: ts.Node | None, type_params: frozenset[str]
                ) -> tuple[list[str], list[str], list[tuple[str, Local]]]:
        """(kiểu tham số như viết cho qualname, khoá kiểu để chọn overload, [(tên, Local)]).
        `params T[] x` thành `T...`."""
        shown: list[str] = []
        keys: list[str] = []
        named: list[tuple[str, Local]] = []
        self._defaults = 0
        if plist is None:
            return shown, keys, named
        is_params = False
        pending_type: ts.Node | None = None
        for i, c in enumerate(plist.children):
            fname = plist.field_name_for_child(i)
            if c.type == "params":
                is_params = True
            elif c.type == "parameter":
                tnode = c.child_by_field_name("type")
                pname = _text(c.child_by_field_name("name"), self.data)
                if self._has_default(c):
                    self._defaults += 1
                shown.append(short_type(_text(tnode, self.data)) if tnode is not None else "?")
                keys.append(type_key(_text(tnode, self.data)) or "?" if tnode is not None
                            else "?")
                if pname:
                    named.append((pname, self._local(tnode, type_params)))
            elif fname == "type":  # `params string[] b`: con trực tiếp của parameter_list
                pending_type = c
            elif fname == "name" and pending_type is not None:
                base = short_type(_text(pending_type, self.data))
                key = type_key(_text(pending_type, self.data)) or "?"
                shown.append(base.removesuffix("[]") + "..." if is_params else base)
                keys.append(key.removesuffix("[]") + "..." if is_params else key)
                named.append((_text(c, self.data), self._local(pending_type, type_params)))
                pending_type = None
        return shown, keys, named

    def _has_default(self, param: ts.Node) -> bool:
        """`int c = 1`: con có tên ngoài kiểu, tên, attribute và modifier là giá trị mặc
        định."""
        known = {param.child_by_field_name("type"), param.child_by_field_name("name")}
        ids = {n.id for n in known if n is not None}
        return any(c.id not in ids and c.type not in ("attribute_list", "modifier", "comment")
                   for c in param.named_children)

    def _method(self, node: ts.Node, jt: JavaType, is_static: bool = False,
                parent: JavaMethod | None = None) -> None:
        kind = node.type
        mods = _modifiers(node, self.data)
        if kind == "constructor_declaration":
            name = STATIC_CONSTRUCTOR_NAME if "static" in mods else CONSTRUCTOR_NAME
        elif kind == "destructor_declaration":
            name = "~" + _text(node.child_by_field_name("name"), self.data)
        elif kind == "operator_declaration":
            name = "operator " + _text(node.child_by_field_name("operator"), self.data)
        elif kind == "conversion_operator_declaration":
            word = next((c.type for c in node.children if c.type in ("implicit", "explicit")),
                        "")
            # Kiểu đích là một phần của chữ ký: `explicit operator decimal` khác `double`.
            target = short_type(_text(node.child_by_field_name("type"), self.data))
            name = f"{word} operator {target}"
        else:
            name = _text(node.child_by_field_name("name"), self.data)
        if not name:
            return
        iface = self._explicit_interface(node)
        if iface:  # `IEnumerator IEnumerable.GetEnumerator()`: chỉ gọi được qua interface
            name = f"{iface}.{name}"
        own_params = self._type_param_list(node)
        type_params = jt.type_params | frozenset(own_params)
        shown, keys, named = self._params(node.child_by_field_name("parameters"), type_params)
        defaults = self._defaults
        method = JavaMethod(qualname="", name=name, owner=jt.qualname,
                            line=node.start_point[0] + 1, end_line=node.end_point[0] + 1,
                            params=keys,
                            varargs=bool(shown) and shown[-1].endswith("..."),
                            is_constructor=name == CONSTRUCTOR_NAME,
                            is_static=is_static or "static" in mods,
                            is_private=self._is_private(mods, jt) and parent is None
                            and not iface,
                            annotations=_attributes(node, self.data), type_params=type_params)
        if defaults:
            method.min_params = len(shown) - defaults - (1 if method.varargs else 0)
        if parent is not None:  # local function thấy biến của method chứa nó
            method.locals.update(parent.locals)
        for pname, local in named:
            if method.varargs and pname == named[-1][0]:
                local = Local(local.type, ANNOTATION) if local.type else local
            method.locals[pname] = local
        if kind == "method_declaration" or kind == "local_function_statement":
            ret_node = node.child_by_field_name("returns") or node.child_by_field_name("type")
            ret = self._local(ret_node, type_params)
            method.return_type, method.return_args = ret.type, ret.args
            if ret.type in ("Task", "ValueTask") and ret.args:
                method.return_type, method.return_args = ret.args[0] or None, ()
        elif kind in ("operator_declaration", "conversion_operator_declaration"):
            ret = self._local(node.child_by_field_name("type"), type_params)
            method.return_type, method.return_args = ret.type, ret.args
        prefix = parent.qualname if parent is not None else jt.qualname
        generic = f"<{','.join(own_params)}>" if own_params else ""
        method.qualname = f"{prefix}.{name}{generic}({','.join(shown)})"
        if parent is not None:
            # Local function cùng tên ở hai nhánh (`if`/`else`) là hai hàm khác nhau.
            n = 2
            base = method.qualname
            while any(m.qualname == method.qualname for m in self.unit.methods):
                method.qualname = f"{base}#{n}"
                n += 1
        if iface:
            self._map("explicit", method.qualname, iface)
        if method.params and self._is_extension(node.child_by_field_name("parameters")):
            self._map("extensions", method.qualname, method.params[0].removesuffix("..."))
        self._flags(method, mods)
        self.unit.methods.append(method)
        if parent is not None:
            self._map("parents", method.qualname, parent.qualname)
            self._mark("function_nodes", method.qualname)
        for c in node.children:
            if c.type == "constructor_initializer":
                self._ctor_initializer(c, method, jt)
        body = node.child_by_field_name("body")
        if body is None:
            body = next((c for c in node.named_children if c.type in (
                "block", "arrow_expression_clause")), None)
        self._walk(body, method.qualname, method.locals, jt, method)

    def _explicit_interface(self, node: ts.Node) -> str:
        """Interface của cài đặt tường minh `R IFoo.M()`, `int IFoo.P { get; }`; "" nếu
        không."""
        spec = next((c for c in node.named_children if c.type == "explicit_interface_specifier"),
                    None)
        if spec is None:
            return ""
        target = next((c for c in spec.named_children if c.type not in _COMMENTS), None)
        return type_key(_text(target, self.data)) if target is not None else ""

    def _is_extension(self, plist: ts.Node | None) -> bool:
        """Tham số đầu có `this`: `static string Slug(this string s)`."""
        first = next((c for c in plist.named_children if c.type == "parameter"),
                     None) if plist is not None else None
        return first is not None and any(
            c.type == "modifier" and _text(c, self.data) == "this" for c in first.children)

    def _ctor_initializer(self, node: ts.Node, method: JavaMethod, jt: JavaType) -> None:
        word = next((c.type for c in node.children if c.type in ("this", "base")), "")
        args = next((c for c in node.named_children if c.type == "argument_list"), None)
        exprs = _arg_exprs(args)
        call_kind = THIS_CONSTRUCTOR if word == "this" else SUPER_CONSTRUCTOR
        self.unit.calls.append(JavaCall(
            method.qualname, node.start_point[0] + 1, call_kind, CONSTRUCTOR_NAME, None,
            len(exprs), tuple(self._expr(a) for a in exprs)))
        self._walk(args, method.qualname, method.locals, jt, method)

    # --- kiểu và biến cục bộ ---

    def _local_type(self, type_node: ts.Node | None, type_params: frozenset[str]) -> str | None:
        if type_node is None or type_node.type == "implicit_type":
            return None
        t = type_key(_text(type_node, self.data))
        if not t or t in ("var", "dynamic") or t.split("[", 1)[0] in type_params:
            return None
        return t

    def _args(self, type_node: ts.Node | None, type_params: frozenset[str]) -> tuple[str, ...]:
        if type_node is None:
            return ()
        return tuple("" if a.split("[", 1)[0] in type_params else a
                     for a in type_arguments(_text(type_node, self.data)))

    def _local(self, type_node: ts.Node | None, type_params: frozenset[str],
               via: str = ANNOTATION) -> Local:
        t = self._local_type(type_node, type_params)
        return Local(t, via, self._args(type_node, type_params) if t else ())

    def _declare(self, locals_: dict[str, Local], name: str, local: Local) -> None:
        if not name:
            return
        old = locals_.get(name)
        if old is not None and old.type != local.type:
            locals_[name] = Local(None, ANNOTATION)
        else:
            locals_[name] = local

    # --- thân: lời gọi, biến cục bộ ---

    def _initializer(self, value: ts.Node, type_node: ts.Node | None, scope: str,
                     locals_: dict[str, Local], jt: JavaType, method: JavaMethod | None) -> None:
        """Giá trị khởi tạo có kiểu đích đã biết: `Foo x = new();` là `new Foo()`."""
        if value.type == "implicit_object_creation_expression" and type_node is not None:
            tname = type_key(_text(type_node, self.data))
            args = next((c for c in value.named_children if c.type == "argument_list"), None)
            exprs = _arg_exprs(args)
            if tname:
                self.unit.calls.append(JavaCall(
                    scope, value.start_point[0] + 1, CONSTRUCTOR_CALL, tname, None,
                    len(exprs), tuple(self._expr(a) for a in exprs),
                    init_block=self._init_block))
            for c in value.named_children:
                self._walk(c, scope, locals_, jt, method)
            return
        self._walk(value, scope, locals_, jt, method)

    def _walk(self, node: ts.Node | None, scope: str, locals_: dict[str, Local],
              jt: JavaType, method: JavaMethod | None) -> None:
        """Duyệt bằng ngăn xếp (không đệ quy) để file sâu không làm tràn stack."""
        if node is None:
            return
        tp = method.type_params if method is not None else jt.type_params
        stack = [node]
        while stack:
            n = stack.pop()
            kind = n.type
            if kind == "local_function_statement":
                if method is not None:
                    self._method(n, jt, is_static=method.is_static, parent=method)
                continue
            if kind in _TYPE_DECLS:  # type khai báo trong method: hiếm, bỏ qua
                continue
            if kind == "variable_declaration":
                tnode = n.child_by_field_name("type")
                declared = self._local(tnode, tp)
                is_var = tnode is None or tnode.type == "implicit_type"
                for d in n.named_children:
                    if d.type != "variable_declarator":
                        continue
                    dname = _text(d.child_by_field_name("name"), self.data)
                    value = _value_of(d)
                    if is_var:
                        self._declare(locals_, dname, self._var_type(value, tp))
                    else:
                        self._declare(locals_, dname, declared)
                    if value is not None:
                        self._initializer(value, None if is_var else tnode, scope, locals_,
                                          jt, method)
                continue
            if kind == "foreach_statement":
                left = n.child_by_field_name("left")
                if left is not None and left.type == "identifier":
                    self._declare(locals_, _text(left, self.data),
                                  self._local(n.child_by_field_name("type"), tp))
                elif left is not None:
                    for ident in self._identifiers(left):
                        self._declare(locals_, ident, Local(None, ANNOTATION))
            elif kind in ("catch_declaration", "declaration_pattern", "declaration_expression"):
                dnode = n.child_by_field_name("name")
                if dnode is not None and dnode.type == "identifier":
                    self._declare(locals_, _text(dnode, self.data),
                                  self._local(n.child_by_field_name("type"), tp))
            elif kind == "lambda_expression":
                params = n.child_by_field_name("parameters")
                if params is not None and params.type == "identifier":
                    self._declare(locals_, _text(params, self.data), Local(None, ANNOTATION))
                elif params is not None:
                    for pname, local in self._params(params, tp)[2]:
                        self._declare(locals_, pname, local)
                    for c in params.named_children:  # `(x, y) => ...` không có kiểu
                        if c.type == "parameter" and c.child_by_field_name("type") is None:
                            self._declare(locals_, _text(c.child_by_field_name("name"),
                                                         self.data), Local(None, ANNOTATION))
                body = n.child_by_field_name("body")
                if body is not None:
                    stack.append(body)
                continue
            elif kind == "invocation_expression":
                self._invocation(n, scope, locals_)
            elif kind in ("member_access_expression", "conditional_access_expression"):
                self._access(n, scope)
            elif kind == "object_creation_expression":
                tname = type_key(_text(n.child_by_field_name("type"), self.data))
                exprs = _arg_exprs(n.child_by_field_name("arguments"))
                if tname:
                    self.unit.calls.append(JavaCall(
                        scope, n.start_point[0] + 1, CONSTRUCTOR_CALL, tname, None,
                        len(exprs), tuple(self._expr(a) for a in exprs),
                        init_block=self._init_block))
                for field_name in ("arguments", "initializer"):
                    part = n.child_by_field_name(field_name)
                    if part is not None:
                        stack.append(part)
                continue
            elif kind == "assignment_expression":
                op = next((c.type for c in n.children if not c.is_named), "")
                right = n.child_by_field_name("right")
                if op in ("+=", "-=") and right is not None:
                    self._method_group(right, scope, locals_)
            elif kind == "argument":
                expr = [c for c in n.named_children
                        if c.id != (n.child_by_field_name("name") or n).id]
                if len(expr) == 1:
                    self._method_group(expr[0], scope, locals_)
            stack.extend(reversed(n.named_children))

    def _access(self, n: ts.Node, scope: str) -> None:
        """`x.Name`, `x?.Name` không phải phần được gọi của một lời gọi: có thể là property có
        thân."""
        parent = n.parent
        if parent is not None and parent.type == "invocation_expression":
            fn = parent.child_by_field_name("function")
            if fn is not None and fn.id == n.id:
                return
        if n.type == "conditional_access_expression":
            binding = next((c for c in n.named_children
                            if c.type == "member_binding_expression"), None)
            name = binding.child_by_field_name("name") if binding is not None else None
            expr = n.child_by_field_name("condition")
        else:
            name = n.child_by_field_name("name")
            expr = n.child_by_field_name("expression")
        if name is None or expr is None or name.type != "identifier":
            return
        self.out.accesses.append((self.out.units.index(self.unit), JavaCall(
            scope, n.start_point[0] + 1, METHOD_CALL, _text(name, self.data), self._expr(expr),
            0, (), init_block=self._init_block)))

    def _identifiers(self, node: ts.Node) -> list[str]:
        out = []
        stack = [node]
        while stack:
            n = stack.pop()
            if n.type == "identifier":
                out.append(_text(n, self.data))
            stack.extend(n.named_children)
        return out

    def _var_type(self, value: ts.Node | None, tp: frozenset[str]) -> Local:
        """Kiểu của `var x = <value>`: `new Foo()`, ép kiểu, `as Foo`, literal."""
        if value is None:
            return Local(None, ASSIGNED)
        if value.type == "object_creation_expression":
            tnode = value.child_by_field_name("type")
            return Local(self._local_type(tnode, tp), ASSIGNED, self._args(tnode, tp))
        if value.type == "cast_expression":
            return self._local(value.child_by_field_name("type"), tp)
        if value.type == "as_expression":
            return self._local(value.child_by_field_name("right"), tp)
        if value.type in _LITERALS and value.type != "null_literal":
            return Local(_LITERALS[value.type], ASSIGNED)
        expr = self._expr(value)
        if expr.kind in (CALL, FIELD, NAME, NEW, TYPED):
            # `var x = repo.Find(1)`: resolver suy kiểu từ biểu thức khi cần.
            return Local(None, ASSIGNED, value=expr)
        return Local(None, ASSIGNED)

    def _invocation(self, n: ts.Node, scope: str, locals_: dict[str, Local]) -> None:
        fn = n.child_by_field_name("function")
        exprs = _arg_exprs(n.child_by_field_name("arguments"))
        target = self._callee(fn)
        if target is None:
            return
        name, receiver = target
        if (name == "nameof" and receiver is None) or not _IDENTIFIER.match(name):
            return  # `nameof(x)`; tên rác trong vùng lỗi cú pháp
        self.unit.calls.append(JavaCall(
            scope, n.start_point[0] + 1, METHOD_CALL, name, receiver, len(exprs),
            tuple(self._expr(a) for a in exprs), init_block=self._init_block))

    def _callee(self, fn: ts.Node | None) -> tuple[str, Expr | None] | None:
        """(tên method, receiver) của phần được gọi; None nếu không phải gọi theo tên (gọi
        delegate trong mảng, gọi kết quả của lambda...)."""
        if fn is None:
            return None
        if fn.type == "identifier":
            return _text(fn, self.data), None
        if fn.type == "generic_name":
            return self._simple_name(fn), None
        if fn.type == "member_access_expression":
            name = fn.child_by_field_name("name")
            expr = fn.child_by_field_name("expression")
            if name is None:
                return None
            return self._simple_name(name), self._expr(expr) if expr is not None else Expr(OTHER)
        if fn.type == "conditional_access_expression":  # `x?.Run()`
            binding = next((c for c in fn.named_children
                            if c.type == "member_binding_expression"), None)
            cond = fn.child_by_field_name("condition")
            name = binding.child_by_field_name("name") if binding is not None else None
            if name is None or cond is None:
                return None
            return self._simple_name(name), self._expr(cond)
        return None

    def _simple_name(self, node: ts.Node) -> str:
        if node.type == "generic_name":
            ident = next((c for c in node.named_children if c.type == "identifier"), None)
            return _text(ident, self.data)
        return _text(node, self.data)

    def _method_group(self, node: ts.Node, scope: str, locals_: dict[str, Local]) -> None:
        """Tên method truyền như giá trị (`list.ForEach(Print)`, `Click += OnClick`): thành
        REFERENCES nếu resolver tìm ra method. Biến cục bộ và tham số cùng tên thì bỏ."""
        if node.type == "identifier":
            name = _text(node, self.data)
            if name in locals_ or not name[:1].isupper():
                return
            self.unit.refs.append(JavaRef(scope, node.start_point[0] + 1, Expr(THIS), name,
                                          self._init_block))
        elif node.type == "member_access_expression":
            name_node = node.child_by_field_name("name")
            expr = node.child_by_field_name("expression")
            if name_node is None or expr is None:
                return
            self.unit.refs.append(JavaRef(scope, node.start_point[0] + 1, self._expr(expr),
                                          self._simple_name(name_node), self._init_block))

    def _expr(self, n: ts.Node | None) -> Expr:
        if n is None:
            return Expr(OTHER)
        kind = n.type
        if kind == "this":
            return Expr(THIS)
        if kind == "base":
            return Expr(SUPER)
        if kind == "identifier":
            return Expr(NAME, _text(n, self.data))
        if kind == "generic_name":  # `Result<int>.Ok()`: kiểu ``Result`1``
            return Expr(NAME, type_key(_text(n, self.data)) or self._simple_name(n))
        if kind == "predefined_type":
            return Expr(NAME, normalize(_text(n, self.data)))
        if kind == "postfix_unary_expression" and any(c.type == "!" for c in n.children):
            inner = [c for c in n.named_children if c.type not in _COMMENTS]
            return self._expr(inner[0]) if inner else Expr(OTHER)  # `x!`: bỏ qua null
        if kind == "conditional_access_expression":  # `x?.Name`
            binding = next((c for c in n.named_children
                            if c.type == "member_binding_expression"), None)
            name = binding.child_by_field_name("name") if binding is not None else None
            if name is None:
                return Expr(OTHER)
            return Expr(FIELD, self._simple_name(name),
                        self._expr(n.child_by_field_name("condition")))
        if kind in ("qualified_name", "alias_qualified_name"):
            parts = [p for p in type_key(_text(n, self.data)).split(".") if p]
            if not parts:
                return Expr(OTHER)
            expr = Expr(NAME, parts[0])
            for part in parts[1:]:
                expr = Expr(FIELD, part, expr)
            return expr
        if kind == "member_access_expression":
            name = n.child_by_field_name("name")
            return Expr(FIELD, self._simple_name(name) if name is not None else "",
                        self._expr(n.child_by_field_name("expression")))
        if kind == "invocation_expression":
            target = self._callee(n.child_by_field_name("function"))
            if target is None:
                return Expr(OTHER)
            exprs = _arg_exprs(n.child_by_field_name("arguments"))
            return Expr(CALL, target[0], target[1], len(exprs),
                        tuple(self._expr(a) for a in exprs))
        if kind == "object_creation_expression":
            t = type_key(_text(n.child_by_field_name("type"), self.data))
            return Expr(NEW, t) if t else Expr(OTHER)
        if kind in ("parenthesized_expression", "await_expression", "checked_expression"):
            inner = [c for c in n.named_children if c.type not in _COMMENTS]
            return self._expr(inner[0]) if inner else Expr(OTHER)
        if kind == "cast_expression":
            t = type_key(_text(n.child_by_field_name("type"), self.data))
            return Expr(TYPED, t) if t else Expr(OTHER)
        if kind == "as_expression":
            t = type_key(_text(n.child_by_field_name("right"), self.data))
            return Expr(TYPED, t) if t else Expr(OTHER)
        if kind in _LITERALS:
            return Expr(TYPED, _LITERALS[kind])
        if kind == "integer_literal":
            text = _text(n, self.data).lower()
            return Expr(TYPED, "long" if text.endswith("l") else "int")
        if kind == "real_literal":
            text = _text(n, self.data).lower()
            return Expr(TYPED, {"f": "float", "m": "decimal"}.get(text[-1:], "double"))
        return Expr(OTHER)


def extract(tree: ts.Tree, rel_path: str, data: bytes) -> CsFile:
    return _Extractor(rel_path, data, tree.root_node).run(tree.root_node)
