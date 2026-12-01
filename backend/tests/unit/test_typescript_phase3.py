"""TypeScript/JavaScript giai đoạn 3: lời gọi generic, external_chain (T9), builtin (T10), node
cho hàm bọc, object literal và CommonJS (T11), workspace (T12), OVERRIDES (T13).

Giá trị mong đợi suy ra từ mã nguồn mẫu bên dưới, không chép từ kết quả chạy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from explorer.analysis import CALLS, OVERRIDES, Graph, analyze
from explorer.analysis.entry_points import PACKAGE_ENTRY, entry_decorator_for
from explorer.analysis.parsing.typescript import extract_source
from explorer.analysis.parsing.typescript.model import F_OBJECT, MODULE_EXPORTS
from explorer.analysis.resolve.ts_modules import IN_REPO, MISSING, ModuleResolver


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _calls(graph: Graph) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in graph.edges if e.kind == CALLS}


# --- lời gọi generic ------------------------------------------------------------------------


def test_generic_call_after_prefix_operator_keeps_its_name() -> None:
    # Grammar gói `await this.jwt.verify` thành biểu thức được gọi khi có `<T>`.
    f = extract_source("""
async function run() {
  const a = await this.jwt.verify<{ id: number }>(token);
  if (!svc.check<User>(a)) {}
  plain<T>();
}
""")
    assert sorted(".".join(c.path) for c in f.calls) == ["plain", "svc.check", "this.jwt.verify"]


# --- T9, T10 --------------------------------------------------------------------------------


def test_external_chain_and_builtin(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "src/repo.ts": """
import { z } from "zod";
import { local } from "./util";
export function run(items: string[], when: Date) {
  expect(items).toBe(1);                 // gốc `expect` là toàn cục
  z.string().min(1);                      // gốc `z.string` là package ngoài
  const res = await fetch("/x");          // biến gán từ lời gọi ra ngoài
  res.json();
  local().go();                           // gốc là hàm trong repo: không biết
  const mine = local();
  mine.go();
  items.map(String);                      // chú thích `string[]`
  when.getTime();                         // chú thích `Date`
  "a,b".split(",");                       // literal
  const u = new URL("http://x"); u.toString();
  const m: Map<string, number> = new Map(); m.get("k");
}
""",
        "src/util.ts": "export function local() { return { go() {} }; }\n",
    }))
    by_via = g.stats["calls_by_via"]
    assert by_via["external_chain"] == 3  # toBe, min, res.json
    assert by_via["builtin"] == 5  # map, getTime, split, u.toString, m.get
    assert g.stats["calls_by_reason"]["unknown_receiver"] == 2  # local().go(), mine.go()


def test_builtin_name_declared_by_the_repo_is_not_builtin(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "a.ts": """
type Event = { fire(): void };
class Map { get() {} }
export function run(e: Event, m: Map) { e.fire(); m.get(); }
""",
    }))
    assert g.stats["calls_by_via"].get("builtin", 0) == 0
    assert ("a.ts::run", "a.ts::Map.get") in _calls(g)


def test_require_root_is_not_external_chain() -> None:
    # `require("./a").f()` có gốc trong repo hay ngoài chưa biết, nên không ghi gốc.
    f = extract_source('require("./a").f();\n', "a.js")
    call = next(c for c in f.calls if c.name == "f")
    assert call.recv_root is None


# --- T11 a: hàm bọc ---------------------------------------------------------------------------


def test_wrapped_components_become_functions(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "src/ui.tsx": """
import React, { memo, useCallback } from "react";
export const Button = React.forwardRef<HTMLButtonElement, {}>((props, ref) => <b />);
const Card = memo(function Card() { return <Button />; });
export function Page() {
  const onClick = useCallback(() => { helper(); }, []);
  onClick();
  return <Card />;
}
function helper() {}
""",
    }))
    ids = {n.id for n in g.nodes}
    assert {"src/ui.tsx::Button", "src/ui.tsx::Card", "src/ui.tsx::Page.onClick"} <= ids
    calls = _calls(g)
    assert ("src/ui.tsx::Card", "src/ui.tsx::Button") in calls
    assert ("src/ui.tsx::Page", "src/ui.tsx::Card") in calls
    assert ("src/ui.tsx::Page", "src/ui.tsx::Page.onClick") in calls
    assert ("src/ui.tsx::Page.onClick", "src/ui.tsx::helper") in calls
    # Lời gọi tới hàm bọc vẫn được đếm (external).
    assert g.stats["calls_by_via"]["import_external"] == 3  # forwardRef, memo, useCallback


# --- T11 b: object literal ------------------------------------------------------------------


def test_object_literal_members(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "src/paths.ts": """
export const paths = {
  home: { getHref: () => "/" },
  about: { getHref() { return "/a"; } },
} as const;
export const api = { get, post: (u: string) => u, again() { this.post("x"); } };
export const data = { a: 1, b: "x" };
function get(u: string) { return u; }
""",
        "src/use.ts": """
import { paths, api, data } from "./paths";
export function run() { paths.home.getHref(); paths.about.getHref(); api.get("x"); api.post("y");
  data.a.toFixed(); }
""",
    }))
    calls = _calls(g)
    run = "src/use.ts::run"
    assert (run, "src/paths.ts::paths.home.getHref") in calls
    assert (run, "src/paths.ts::paths.about.getHref") in calls
    assert (run, "src/paths.ts::get") in calls  # `{ get }` trỏ tới hàm cấp module
    assert (run, "src/paths.ts::api.post") in calls
    assert ("src/paths.ts::api.again", "src/paths.ts::api.post") in calls  # `this` là `api`
    ids = {n.id for n in g.nodes}
    assert "src/paths.ts::paths" not in ids  # object không thành node
    assert "src/paths.ts::data" not in ids


def test_object_only_with_data_is_not_an_object_definition() -> None:
    f = extract_source("export const data = { a: 1, b: [2] };\nconst o = { f() {} };\n")
    forms = {d.qualname: d.form for d in f.defs}
    assert "data" not in forms
    assert forms["o"] == F_OBJECT
    assert forms["o.f"] == "function"


# --- T11 c, d: CommonJS ---------------------------------------------------------------------

CJS = {
    "package.json": '{ "name": "web", "main": "index.js" }',
    "index.js": "module.exports = require('./lib/web');\n",
    "lib/web.js": """
var proto = require('./app');
var Reply = require('./reply');
exports = module.exports = createApplication;
function createApplication() { proto.init(); return new Reply(); }
exports.application = proto;
exports.normalize = function (t) { return t; };
""",
    "lib/app.js": """
var app = exports = module.exports = {};
app.init = function init() { this.set('x'); };
app.set = function set(k) { return k; };
""",
    "lib/reply.js": """
function Reply() { function inner() {} inner(); }
Reply.prototype.send = function (p) { this.code(1); return p; };
Reply.prototype.code = function (c) { return c; };
Reply.create = function () { return new Reply(); };
module.exports = Reply;
""",
    "test/web.test.js": """
const web = require('..');
const { normalize } = require('../lib/web');
const Reply = require('../lib/reply');
it('works', () => {
  web();
  normalize('x');
  web.application.init();
  const r = new Reply();
  r.send(1);
  Reply.create();
  Reply.inner();
});
""",
    "types.ts": "import web = require('./index');\nexport = web;\n",
}


@pytest.fixture(scope="module")
def cjs(tmp_path_factory: pytest.TempPathFactory) -> Graph:
    return analyze(_write(tmp_path_factory.mktemp("cjs"), CJS), name="cjs")


def test_commonjs_nodes(cjs: Graph) -> None:
    ids = {n.id for n in cjs.nodes}
    assert {"lib/app.js::app.init", "lib/app.js::app.set", "lib/web.js::exports.normalize",
            "lib/reply.js::Reply.send", "lib/reply.js::Reply.code",
            "lib/reply.js::Reply.create"} <= ids
    nodes = {n.id: n for n in cjs.nodes}
    assert nodes["lib/reply.js::Reply.send"].kind == "method"
    assert nodes["lib/reply.js::Reply.send"].parent == "lib/reply.js::Reply"


def test_commonjs_calls(cjs: Graph) -> None:
    calls = _calls(cjs)
    t = "test/web.test.js::works"
    assert (t, "lib/web.js::createApplication") in calls  # `require('..')` theo `main`
    assert (t, "lib/web.js::exports.normalize") in calls
    assert (t, "lib/app.js::app.init") in calls
    assert (t, "lib/reply.js::Reply.send") in calls  # `new Reply()` rồi `r.send()`
    assert (t, "lib/reply.js::Reply.create") in calls
    assert ("lib/web.js::createApplication", "lib/app.js::app.init") in calls
    assert ("lib/app.js::app.init", "lib/app.js::app.set") in calls
    assert ("lib/reply.js::Reply.send", "lib/reply.js::Reply.code") in calls
    # Hàm lồng trong thân `Reply` không phải thuộc tính của nó.
    assert (t, "lib/reply.js::Reply.inner") not in calls


def test_export_equals_is_module_exports() -> None:
    f = extract_source("import web = require('./index');\nexport = web;\n", "types.ts")
    assert [(e.exported, e.local) for e in f.exports] == [(MODULE_EXPORTS, "web")]


# --- T12: workspace -------------------------------------------------------------------------

WORKSPACE = {
    "package.json": '{ "name": "root", "private": true, "workspaces": ["packages/*"] }',
    "packages/core/package.json": """{
  "name": "@acme/core",
  "exports": { ".": { "types": "./dist/index.d.ts", "import": "./dist/index.mjs" },
               "./sub": "./dist/sub/index.mjs" }
}""",
    "packages/core/src/index.ts": """
export function core() { return helper(); }
function helper() { return 1; }
export * from "./more";
""",
    "packages/core/src/more.ts": "export function more() {}\nexport function hidden2() {}\n",
    "packages/core/src/sub/index.ts": "export function sub() {}\n",
    "packages/app/package.json": '{ "name": "@acme/app", "private": true, "main": "src/main.ts" }',
    "packages/app/src/main.ts": """
import { core } from "@acme/core";
import { sub } from "@acme/core/sub";
import { nope } from "@acme/core/nope";
import React from "react";
export function main() { core(); sub(); nope(); }
""",
}


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Graph:
    return analyze(_write(tmp_path_factory.mktemp("ws"), WORKSPACE), name="ws")


def test_workspace_imports_resolve_to_sources(workspace: Graph) -> None:
    calls = _calls(workspace)
    main = "packages/app/src/main.ts::main"
    assert (main, "packages/core/src/index.ts::core") in calls
    assert (main, "packages/core/src/sub/index.ts::sub") in calls
    assert workspace.stats["calls_by_reason"]["missing_module"] == 1  # @acme/core/nope


def test_package_exports_are_entry_points(workspace: Graph) -> None:
    nodes = {n.id: n for n in workspace.nodes}

    def entry(node_id: str) -> str | None:
        n = nodes[node_id]
        return entry_decorator_for(n.path, n.decorators)

    assert entry("packages/core/src/index.ts::core") == PACKAGE_ENTRY
    assert entry("packages/core/src/more.ts::more") == PACKAGE_ENTRY  # qua `export *`
    assert entry("packages/core/src/index.ts::helper") is None  # không export
    assert entry("packages/app/src/main.ts::main") is None  # package `private`


def test_module_resolver_package_entries() -> None:
    files = {"pkgs/a/src/index.ts", "pkgs/b/lib/b.js", "pkgs/c/index.js"}
    configs = {
        "pkgs/a/package.json": {"name": "a", "main": "dist/a.cjs.js", "module": "dist/a.esm.js"},
        "pkgs/b/package.json": {"name": "b", "main": "lib/b.js"},
        "pkgs/c/package.json": {"name": "c"},
        "pkgs/d/package.json": {"name": "d", "main": "dist/index.js"},
    }
    m = ModuleResolver(files, configs)
    assert m.resolve("x.ts", "a").path == "pkgs/a/src/index.ts"  # dist -> src/index
    assert m.resolve("x.ts", "b").path == "pkgs/b/lib/b.js"
    assert m.resolve("x.ts", "c").path == "pkgs/c/index.js"
    assert m.resolve("x.ts", "d").kind == MISSING
    assert m.resolve("pkgs/b/test/t.js", "..").kind == IN_REPO  # thư mục có package.json
    assert m.resolve("pkgs/b/test/t.js", "..").path == "pkgs/b/lib/b.js"


# --- T13: OVERRIDES -------------------------------------------------------------------------


def test_overrides_edges(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "a.ts": """
export class Base { run() {} stop() {} static make() {} }
export class Mid extends Base { run() {} }
export class Leaf extends Mid { run() {} stop() {} static make() {} constructor() { super(); } }
interface Shape { area(): number }
export class Sq implements Shape { area() { return 1; } }
""",
    }))
    got = {(e.source, e.target) for e in g.edges if e.kind == OVERRIDES}
    assert got == {
        ("a.ts::Mid.run", "a.ts::Base.run"),
        ("a.ts::Leaf.run", "a.ts::Mid.run"),  # lớp cha gần nhất
        ("a.ts::Leaf.stop", "a.ts::Base.stop"),
    }
