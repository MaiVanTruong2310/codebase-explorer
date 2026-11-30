"""TypeScript và JavaScript (một họ, quyết định T1): parse bằng `parsing/typescript`, resolve
module bằng `resolve/ts_modules.py`, resolve lời gọi bằng `resolve/ts_resolver.py`, rồi thêm
node, cạnh CALLS, USES_FIXTURE, IMPORTS, INHERITS.

- Mỗi file ghi ngôn ngữ riêng (`typescript` cho `.ts .tsx .mts .cts`, `javascript` cho
  `.js .jsx .mjs .cjs`) để thống kê `files_by_language`, nhưng mọi file dùng chung một index:
  TS import JS và ngược lại.
- Bỏ qua `.d.ts` (T3), `*.min.js`, `*.bundle.js`.
- Class, interface, enum là node CLASS; method, getter, setter, field là arrow function là
  node METHOD; hàm (gồm `const f = () => {}`) là FUNCTION. Bài test `it/test` là node FUNCTION
  ảo có `is_test`; hook `beforeEach`... là node FUNCTION, mỗi bài test trong cùng describe có
  cạnh USES_FIXTURE tới hook.
- JSX `<Comp />` là cạnh CALLS với `via = "jsx"` (T4).
- IMPORTS: file -> file cho mỗi import, re-export, `require` và `import()` cố định trỏ tới file
  trong repo. Cạnh chỉ tới file được viết trong mã (file barrel), không nhảy qua re-export.
- INHERITS: `extends`, `implements` (class và interface) khi kiểu cha nằm trong repo.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..graph import CALLS, IMPORTS, INHERITS, USES_FIXTURE, GraphBuilder, Node
from ..kinds import CLASS, FUNCTION, METHOD
from ..parsing.typescript import EXTENSIONS, TYPESCRIPT, Parsers, TsFile, parse_file
from ..parsing.typescript.model import (
    F_CLASS,
    F_ENUM,
    F_FUNCTION,
    F_HOOK,
    F_INTERFACE,
    F_METHOD,
    F_TEST,
)
from ..resolve import HIGH, RESOLVED, confidence
from ..resolve.ts_modules import IN_REPO, ModuleResolver, is_config_file, parse_jsonc
from ..resolve.ts_resolver import CLASS_FORMS, TsIndex, TsResolver, node_id
from ..test_detection import is_ts_test_file
from .base import SourceText

_NODE_KIND = {F_CLASS: CLASS, F_INTERFACE: CLASS, F_ENUM: CLASS, F_FUNCTION: FUNCTION,
              F_TEST: FUNCTION, F_HOOK: FUNCTION, F_METHOD: METHOD}
_SKIP_SUFFIXES = (".d.ts", ".d.mts", ".d.cts", ".min.js", ".bundle.js")


def skipped_file(rel_path: str) -> bool:
    """File khai báo kiểu (`.d.ts`) và file đã nén hoặc gộp: không phân tích."""
    return rel_path.endswith(_SKIP_SUFFIXES)


class TypeScriptLanguage:
    name = TYPESCRIPT
    extensions = frozenset(EXTENSIONS)
    # Thư mục build và cache của các công cụ JS; `node_modules`, `dist`, `build` đã nằm trong
    # SKIP_DIRS chung.
    skip_dirs = frozenset({"dist", "build", ".next", ".nuxt", ".output", "coverage", ".turbo",
                           ".svelte-kit", "storybook-static"})

    def is_config(self, file_name: str) -> bool:
        """File cấu hình cần đọc cùng mã nguồn (`tsconfig*.json`, `jsconfig*.json`)."""
        return is_config_file(file_name)

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        configs: dict[str, dict[str, Any]] = {}
        code: list[SourceText] = []
        for s in sources:
            if is_config_file(s.rel_path.rsplit("/", 1)[-1]):
                parsed = parse_jsonc(s.data)
                if parsed is not None:
                    configs[s.rel_path] = parsed
            elif not skipped_file(s.rel_path):
                code.append(s)
        parsers = Parsers()
        files = [parse_file(parsers, s.rel_path, s.data, is_ts_test_file(s.rel_path))
                 for s in code]
        add_ts_graph(builder, files, configs)


def add_ts_graph(b: GraphBuilder, files: list[TsFile],
                 configs: dict[str, dict[str, Any]] | None = None) -> None:
    modules = ModuleResolver({f.rel_path for f in files}, configs or {})
    index = TsIndex(files, modules)
    resolver = TsResolver(index)
    for f in files:
        _add_nodes(b, f)
    for f in files:
        for call in f.calls:
            res = resolver.resolve(call, f)
            b.count_resolution(res)
            level = confidence(res)
            if level is None or res.kind != RESOLVED or not res.callee_id:
                continue
            source = node_id(f.rel_path, call.scope) if call.scope else f.rel_path
            b.edge(source, res.callee_id, CALLS, level, call.line)
        for test, hook in f.fixture_uses:
            b.edge(node_id(f.rel_path, test), node_id(f.rel_path, hook), USES_FIXTURE, HIGH)
        for imp in f.imports:
            mod = modules.resolve(f.rel_path, imp.specifier)
            if mod.kind == IN_REPO and mod.path != f.rel_path:
                b.edge(f.rel_path, mod.path, IMPORTS)
    for (rel_path, qual), d in index.defs.items():
        if d.form not in CLASS_FORMS:
            continue
        for sup in index.supers(rel_path, qual, implements=True):
            sup_def = index.get(sup)
            if sup_def is not None and sup_def.form in CLASS_FORMS:
                b.edge(node_id(rel_path, qual), node_id(sup.file, sup.qual), INHERITS)


def _add_nodes(b: GraphBuilder, f: TsFile) -> None:
    b.add_file(f.rel_path, f.lines, f.has_error, f.language)
    seen: set[str] = set()
    for d in f.defs:
        kind = _NODE_KIND.get(d.form)
        if kind is None:  # namespace: không thành node
            continue
        nid = node_id(f.rel_path, d.qualname)
        if nid in seen:
            continue
        seen.add(nid)
        parent = node_id(f.rel_path, d.parent) if d.parent else f.rel_path
        # Bài test và hook có tên là cả chuỗi tiêu đề (`Button > renders`).
        b.add_node(Node(nid, kind, d.name, f.rel_path, parent, qualname=d.qualname, line=d.line,
                        end_line=d.end_line, decorators=list(d.decorators),
                        is_test=d.form == F_TEST))


__all__ = ["TypeScriptLanguage", "add_ts_graph", "skipped_file"]
