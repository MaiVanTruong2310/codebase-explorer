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
- REFERENCES: mọi lần nhắc tới tên hàm mà không gọi (đối số, thuộc tính JSX, giá trị của
  object literal, `return f`, phép gán, nhánh `cond ? f : g`...) tìm qua scope, import hoặc
  `this.m`. Ý tưởng từ cạnh USAGE của codebase-memory-mcp.
- Lời gọi ambiguous (gọi qua interface có nhiều class implements) có hơn
  MAX_AMBIGUOUS_CANDIDATES ứng viên thành `Ref`, không thành cạnh.
- Điểm vào Next.js: hàm được export theo quy ước file (`app/**/page.tsx`, `route.ts`,
  `pages/**`, `middleware.ts`) trong thư mục có `next.config.*` được ghi thêm một decorator
  giả `next:<loại>` (ví dụ `next:page`), để dead code không báo chúng. Xem `next_entries`.

Giai đoạn 3:
- Node mới (T11): hàm bọc `memo`/`forwardRef`/`observer`/`useCallback` là FUNCTION mang tên
  biến; thuộc tính là hàm của object literal cấp module (`api.get`), của `module.exports` và
  `exports.f`, của `X.f = function`; `X.prototype.m = function` là METHOD `X.m`. Object không
  thành node.
- `package.json` được đọc như file cấu hình (T12): import tên package trong repo trỏ tới file
  nguồn của entry; hàm, class mà entry của package không `private` export ra được ghi decorator
  giả `package:export` (API thư viện). Xem `package_entries`.
- OVERRIDES (T13): method -> method cùng tên gần nhất của lớp cha trong repo, xem `overridden`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..entry_points import PACKAGE_ENTRY
from ..graph import (
    CALLS,
    IMPORTS,
    INHERITS,
    MAX_AMBIGUOUS_CANDIDATES,
    OVERRIDES,
    REFERENCES,
    USES_FIXTURE,
    GraphBuilder,
    Node,
    Ref,
)
from ..kinds import CLASS, FUNCTION, METHOD
from ..parsing.typescript import EXTENSIONS, TYPESCRIPT, Parsers, TsDef, TsFile, parse_file
from ..parsing.typescript.model import (
    F_CLASS,
    F_ENUM,
    F_FUNCTION,
    F_HOOK,
    F_INTERFACE,
    F_METHOD,
    F_TEST,
)
from ..resolve import AMBIGUOUS, HIGH, RESOLVED, confidence
from ..resolve.ts_modules import IN_REPO, ModuleResolver, is_config_file, parse_jsonc
from ..resolve.ts_resolver import CLASS_FORMS, CONSTRUCTOR, TsIndex, TsResolver, node_id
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
    entries = next_entries(files)
    for key in package_entries(index, modules):
        entries.setdefault(key, PACKAGE_ENTRY)
    for f in files:
        _add_nodes(b, f, entries)
    for f in files:
        for call in f.calls:
            res = resolver.resolve(call, f)
            b.count_resolution(res)
            level = confidence(res)
            if level is None:
                continue
            source = node_id(f.rel_path, call.scope) if call.scope else f.rel_path
            if res.kind == RESOLVED and res.callee_id:
                b.edge(source, res.callee_id, CALLS, level, call.line)
            elif res.kind == AMBIGUOUS:
                if len(res.candidates) > MAX_AMBIGUOUS_CANDIDATES:
                    b.add_ref(Ref(source, call.line, call.name, res.via, sorted(res.candidates)))
                    continue
                for target in res.candidates:
                    b.edge(source, target, CALLS, level, call.line)
        for ref in f.refs:
            referenced = resolver.resolve_reference(ref, f)
            source = node_id(f.rel_path, ref.scope) if ref.scope else f.rel_path
            if referenced is not None and referenced != source:
                b.edge(source, referenced, REFERENCES, None, ref.line)
        for test, hook in f.fixture_uses:
            b.edge(node_id(f.rel_path, test), node_id(f.rel_path, hook), USES_FIXTURE, HIGH)
        for imp in f.imports:
            mod = modules.resolve(f.rel_path, imp.specifier)
            if mod.kind == IN_REPO and mod.path != f.rel_path:
                b.edge(f.rel_path, mod.path, IMPORTS)
    for (rel_path, qual), d in index.defs.items():
        if d.form in CLASS_FORMS:
            for sup in index.supers(rel_path, qual, implements=True):
                sup_def = index.get(sup)
                # `interface Request extends Request {}` (mở rộng kiểu toàn cục cùng tên):
                # tên cha trỏ ngược về chính nó, không phải kế thừa.
                if (sup_def is not None and sup_def.form in CLASS_FORMS
                        and (sup.file, sup.qual) != (rel_path, qual)):
                    b.edge(node_id(rel_path, qual), node_id(sup.file, sup.qual), INHERITS)
        elif d.form == F_METHOD and not d.is_static and d.name != CONSTRUCTOR:
            for target in overridden(index, rel_path, d):
                b.edge(node_id(rel_path, qual), target, OVERRIDES)


def overridden(index: TsIndex, rel_path: str, method: TsDef) -> list[str]:
    """Method cùng tên gần nhất trên chuỗi lớp cha trong repo mà `method` ghi đè (T13). Chỉ so
    tên, không so tham số. Method của interface và method `abstract` không có node nên không có
    cạnh tới chúng."""
    owner = index.defs.get((rel_path, method.parent)) if method.parent else None
    if owner is None or owner.form != F_CLASS:
        return []
    out: list[str] = []
    seen = {(rel_path, owner.qualname)}
    queue = index.supers(rel_path, owner.qualname)
    while queue:
        sup = queue.pop(0)
        sup_def = index.get(sup)
        if sup_def is None or sup_def.form != F_CLASS or (sup.file, sup.qual) in seen:
            continue
        seen.add((sup.file, sup.qual))
        match = index.defs.get((sup.file, f"{sup.qual}.{method.name}"))
        if match is not None and match.form == F_METHOD and not match.is_static:
            out.append(node_id(sup.file, match.qualname))
        else:
            queue.extend(index.supers(sup.file, sup.qual))
    return out


# Next.js: tên file theo quy ước của App Router và các export mà framework gọi.
_NEXT_APP_FILES = frozenset({"page", "layout", "template", "loading", "error", "global-error",
                             "not-found", "default", "route", "opengraph-image",
                             "twitter-image", "icon", "apple-icon", "sitemap", "robots",
                             "manifest"})
_NEXT_ROUTE_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_NEXT_APP_EXPORTS = frozenset({"generateMetadata", "generateStaticParams", "generateViewport",
                               "generateSitemaps", "generateImageMetadata"})
_NEXT_PAGES_EXPORTS = frozenset({"getServerSideProps", "getStaticProps", "getStaticPaths",
                                 "getInitialProps"})
_NEXT_CONFIG_STEMS = ("next.config",)


def next_entries(files: list[TsFile]) -> dict[tuple[str, str], str]:
    """(file, qualname) -> decorator giả `next:<loại>` cho hàm Next.js gọi theo quy ước file.

    Chỉ áp dụng trong thư mục có `next.config.*`, để thư mục `pages/` của dự án Vite không bị
    coi là Next.js. Export là re-export hoặc giá trị không phải định nghĩa thì bỏ qua.
    """
    roots = sorted({f.rel_path.rpartition("/")[0] for f in files
                    if f.rel_path.rpartition("/")[2].rsplit(".", 1)[0] in _NEXT_CONFIG_STEMS})
    out: dict[tuple[str, str], str] = {}
    for f in files:
        root = next((r for r in reversed(roots)
                     if not r or f.rel_path.startswith(r + "/")), None)
        if root is None:
            continue
        rel = f.rel_path[len(root) + 1:] if root else f.rel_path
        parts = rel.split("/")
        if parts[0] == "src":
            parts = parts[1:]
        stem = parts[-1].rsplit(".", 1)[0]
        wanted: dict[str, str] = {}
        if parts[0] == "app" and stem in _NEXT_APP_FILES:
            wanted["default"] = f"next:{stem}"
            names = _NEXT_ROUTE_METHODS if stem == "route" else _NEXT_APP_EXPORTS
            wanted.update({n: f"next:{stem}" for n in names})
        elif parts[0] == "pages" and len(parts) > 1:
            wanted["default"] = "next:pages"
            wanted.update({n: "next:pages" for n in _NEXT_PAGES_EXPORTS})
        elif len(parts) == 1 and stem in ("middleware", "instrumentation"):
            wanted = {"default": f"next:{stem}", stem: f"next:{stem}",
                      "register": f"next:{stem}"}
        for e in f.exports:
            marker = wanted.get(e.exported)
            if marker and e.specifier is None and e.local in f.module_defs:
                out[(f.rel_path, f.module_defs[e.local])] = marker
    return out


def package_entries(index: TsIndex, modules: ModuleResolver) -> set[tuple[str, str]]:
    """(file, qualname) được export từ entry của package không `private` trong repo (T12)."""
    out: set[tuple[str, str]] = set()
    for entry in modules.library_entries():
        out |= index.exported_defs(entry)
    return out


def _add_nodes(b: GraphBuilder, f: TsFile,
               entries: dict[tuple[str, str], str] | None = None) -> None:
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
                        end_line=d.end_line,
                        decorators=[*d.decorators, *_entry(entries, f.rel_path, d.qualname)],
                        is_test=d.form == F_TEST))


def _entry(entries: dict[tuple[str, str], str] | None, rel_path: str, qual: str) -> list[str]:
    marker = (entries or {}).get((rel_path, qual))
    return [marker] if marker else []


__all__ = ["TypeScriptLanguage", "add_ts_graph", "next_entries", "skipped_file"]
