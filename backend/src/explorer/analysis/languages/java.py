"""Java: parse bằng `parsing/java`, resolve bằng `resolve/java_resolver.py`, rồi thêm node,
cạnh CALLS, INHERITS, OVERRIDES, IMPORTS, REFERENCES và đánh dấu bài test.

- Type (class, interface, enum, record, annotation) là node CLASS; method và constructor là
  node METHOD, con của type. Type lồng là con của type bao ngoài.
- OVERRIDES: method -> method cùng tên và cùng chữ ký (kiểu tham số rút gọn) gần nhất trên
  mỗi nhánh lớp cha/interface trong repo. So chữ ký theo tên kiểu ngắn nên có thể nhầm khi hai
  kiểu khác package cùng tên; generic của lớp cha (`Repo<T>.save(T)` với `save(Order)`) không
  khớp.
- IMPORTS: file -> file chứa type được `import` đơn hoặc `import static` trong repo. Không vẽ
  cạnh cho `import pkg.*` và cho type cùng package (Java không cần import).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..graph import (
    CALLS,
    IMPORTS,
    INHERITS,
    JAVA,
    MAX_AMBIGUOUS_CANDIDATES,
    OVERRIDES,
    REFERENCES,
    GraphBuilder,
    Node,
    Ref,
)
from ..kinds import CLASS, METHOD
from ..parsing.java import JavaFile, extract, new_parser
from ..parsing.java.model import CONSTRUCTOR_NAME
from ..resolve import RESOLVED, confidence
from ..resolve.java_resolver import JavaIndex, JavaResolver, TypeInfo, type_fqn
from ..test_detection import is_java_test, java_test_annotations
from .base import SourceText


class JavaLanguage:
    name = JAVA
    extensions = frozenset({".java"})
    # Thư mục build của Maven, Gradle và IntelliJ; code sinh ra trong đó không phải mã nguồn.
    skip_dirs = frozenset({"target", ".gradle", "out", ".mvn"})

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        parser = new_parser()
        files = [extract(parser.parse(s.data), s.rel_path, s.data) for s in sources]
        add_java_graph(builder, files)


def add_java_graph(b: GraphBuilder, files: list[JavaFile]) -> None:
    index = JavaIndex(files)
    resolver = JavaResolver(index)
    tests = java_test_annotations({jt.name: jt.annotations for jf in files for jt in jf.types
                                   if jt.kind == "annotation"})
    for jf in files:
        _add_nodes(b, jf, tests)
    for jf in files:
        for call in jf.calls:
            res = resolver.resolve(call, jf)
            b.count_resolution(res)
            level = confidence(res)
            if level is None:
                continue
            source = _scope_node(jf, call.scope)
            if res.kind == RESOLVED and res.callee_id:
                targets = [res.callee_id]
            elif len(res.candidates) > MAX_AMBIGUOUS_CANDIDATES:
                b.add_ref(Ref(source, call.line, call.name, res.via, sorted(res.candidates)))
                continue
            else:
                targets = res.candidates
            # Như Python, lời gọi đệ quy vẫn thành cạnh; truy vấn tự bỏ cạnh tự nối khi cần.
            for target in targets:
                b.edge(source, target, CALLS, level, call.line)
        for ref in jf.refs:
            referenced = resolver.resolve_reference(ref.receiver, ref.name, jf, ref.scope)
            source = _scope_node(jf, ref.scope)
            if referenced is not None and referenced != source:
                b.edge(source, referenced, REFERENCES, None, ref.line)
        _add_imports(b, jf, index)
    for info in index.types.everything():
        _add_inherits(b, info, index)
        _add_overrides(b, info, index)


def _scope_node(jf: JavaFile, scope: str) -> str:
    return f"{jf.rel_path}::{scope}"


def _add_nodes(b: GraphBuilder, jf: JavaFile, test_annotations: frozenset[str]) -> None:
    b.add_file(jf.rel_path, jf.lines, jf.has_error, JAVA)
    seen: set[str] = set()
    for jt in jf.types:
        node_id = _scope_node(jf, jt.qualname)
        if node_id in seen:
            continue
        seen.add(node_id)
        parent = _scope_node(jf, jt.outer) if jt.outer else jf.rel_path
        b.add_node(Node(node_id, CLASS, jt.name, jf.rel_path, parent, qualname=jt.qualname,
                        line=jt.line, end_line=jt.end_line, decorators=list(jt.annotations)))
    for m in jf.methods:
        node_id = _scope_node(jf, m.qualname)
        if node_id in seen:
            continue
        seen.add(node_id)
        b.add_node(Node(node_id, METHOD, m.name, jf.rel_path, _scope_node(jf, m.owner),
                        qualname=m.qualname, line=m.line, end_line=m.end_line,
                        decorators=list(m.annotations),
                        is_test=not m.is_constructor
                        and is_java_test(m.annotations, test_annotations)))


def _add_imports(b: GraphBuilder, jf: JavaFile, index: JavaIndex) -> None:
    # `import static p.Util.*` nhắm vào một class cụ thể nên cũng là cạnh file -> file.
    targets = [*jf.imports.values(), *jf.static_imports.values(), *jf.static_star_imports]
    for fqn in targets:
        with index.near(jf):
            info = index.types.get(fqn)
        if info is not None and info.file.rel_path != jf.rel_path:
            b.edge(jf.rel_path, info.file.rel_path, IMPORTS)


def _add_inherits(b: GraphBuilder, info: TypeInfo, index: JavaIndex) -> None:
    for sup in index.supertypes(info)[0]:
        b.edge(info.node_id, sup.node_id, INHERITS)


def _signature(params: list[str]) -> tuple[str, ...]:
    return tuple(p[:-3] + "[]" if p.endswith("...") else p for p in params)


def _add_overrides(b: GraphBuilder, info: TypeInfo, index: JavaIndex) -> None:
    """Mỗi method (không phải constructor, không static, không private) nối tới method cùng
    chữ ký gần nhất trên từng nhánh tổ tiên; nhánh đã gặp method khớp thì không đi tiếp. Method
    private của lớp cha không bị ghi đè nên được bỏ qua (tìm tiếp lên trên). `T...` và `T[]`
    là cùng chữ ký."""
    for overloads in info.methods.values():
        for mi in overloads:
            m = mi.method
            if m.is_constructor or m.is_static or m.is_private or m.name == CONSTRUCTOR_NAME:
                continue
            sig = _signature(m.params)
            seen = {info.fqn}
            queue = list(index.supertypes(info)[0])
            while queue:
                sup = queue.pop(0)
                if sup.fqn in seen:
                    continue
                seen.add(sup.fqn)
                match = next((o for o in sup.methods.get(m.name, [])
                              if _signature(o.method.params) == sig
                              and not o.method.is_static and not o.method.is_private),
                             None)
                if match is not None:
                    b.edge(mi.node_id, match.node_id, OVERRIDES)
                else:
                    queue.extend(index.supertypes(sup)[0])


__all__ = ["JavaLanguage", "add_java_graph", "type_fqn"]
