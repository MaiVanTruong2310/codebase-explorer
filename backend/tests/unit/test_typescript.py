"""TypeScript/JavaScript (giai đoạn 1): trích xuất, resolve module, resolve lời gọi, bài test ảo
và đồ thị đầy đủ qua `analyze`.

Giá trị mong đợi suy ra từ mã nguồn mẫu bên dưới, không chép từ kết quả chạy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from explorer.analysis import CALLS, IMPORTS, INHERITS, USES_FIXTURE, Graph, analyze
from explorer.analysis.parsing.typescript import extract_source
from explorer.analysis.parsing.typescript.extractor import preprocess
from explorer.analysis.parsing.typescript.model import (
    B_DEF,
    B_FREE,
    B_IMPORT,
    B_LOCAL,
    B_THIS,
    F_HOOK,
    F_TEST,
    TsExport,
)
from explorer.analysis.resolve import EXTERNAL, RESOLVED, UNRESOLVED
from explorer.analysis.resolve.ts_modules import (
    EXTERNAL as MOD_EXTERNAL,
)
from explorer.analysis.resolve.ts_modules import (
    IN_REPO,
    MISSING,
    ModuleResolver,
    parse_jsonc,
    strip_jsonc,
)
from explorer.analysis.test_detection import is_ts_test_file

# --- extractor ------------------------------------------------------------------------------


def _defs(source: str, path: str = "main.ts") -> dict[str, tuple[str, str | None]]:
    f = extract_source(source, path)
    return {d.qualname: (d.form, d.parent) for d in f.defs}


def test_definitions_and_qualnames() -> None:
    defs = _defs("""
export default function () {}
export function top() { function inner() {} const arrow = () => 1; }
const fe = function named() {};
export abstract class A extends B implements I {
  constructor(private repo: Repo) { super(); }
  m() {}
  get v() { return 1; }
  handle = () => {};
  static s() {}
  abstract z(): void;
}
interface I extends K {}
enum E { X }
type T = string;
namespace NS { export function q() {} }
function f(): void;
function f(x?: number) {}
""")
    assert defs == {
        "default": ("function", None),
        "top": ("function", None),
        "top.inner": ("function", "top"),
        "top.arrow": ("function", "top"),
        "fe": ("function", None),
        "A": ("class", None),
        "A.constructor": ("method", "A"),
        "A.m": ("method", "A"),
        "A.v": ("method", "A"),
        "A.handle": ("method", "A"),
        "A.s": ("method", "A"),
        "I": ("interface", None),
        "E": ("enum", None),
        "NS": ("namespace", None),
        "NS.q": ("function", None),
        "f": ("function", None),
    }


def test_heritage_and_decorators() -> None:
    f = extract_source("""
@Controller("cats")
export class CatsController extends Base<Cat> implements OnInit, ns.Destroy {
  @Get(":id") find(@Param() id: string) {}
}
""")
    cls = next(d for d in f.defs if d.qualname == "CatsController")
    method = next(d for d in f.defs if d.qualname == "CatsController.find")
    assert cls.decorators == ["Controller"]
    assert cls.extends == ["Base"]
    assert cls.implements == ["OnInit", "ns.Destroy"]
    assert method.decorators == ["Get"]


def test_javascript_class_heritage_without_extends_clause() -> None:
    f = extract_source("class A extends lib.Base { m() {} }", "a.js")
    assert next(d for d in f.defs if d.qualname == "A").extends == ["lib.Base"]
    assert f.language == "javascript"


def test_bindings_follow_lexical_scope() -> None:
    f = extract_source("""
import { load } from "./api";
import type { Only } from "./types";
function helper() {}
export function run(cb: () => void, items: string[]) {
  helper();
  load();
  cb();
  items.map(x => x);
  console.log("x");
  later();
  const local = () => 1;
  local();
  try { load(); } catch (err) { err.toString(); }
}
function later() {}
""")
    got = {(".".join(c.path), c.binding, c.binding_qual) for c in f.calls}
    assert got == {
        ("helper", B_DEF, "helper"),
        ("load", B_IMPORT, ""),
        ("cb", B_LOCAL, ""),
        ("items.map", B_LOCAL, ""),
        ("console.log", B_FREE, ""),
        ("later", B_DEF, "later"),  # khai báo phía dưới (hoisting)
        ("local", B_DEF, "run.local"),
        ("err.toString", B_LOCAL, ""),
    }
    assert "Only" not in f.import_bindings  # `import type` không dùng để resolve lời gọi


def test_calls_in_callbacks_belong_to_named_scope_and_this_class() -> None:
    f = extract_source("""
class Svc {
  run() { [1].forEach(() => { this.save(); }); setTimeout(function () { this.x(); }); }
  save() {}
}
""")
    calls = {".".join(c.path): (c.scope, c.binding, c.cls) for c in f.calls}
    assert calls["this.save"] == ("Svc.run", B_THIS, "Svc")
    # `function` đổi `this`, nên không còn là instance của Svc.
    assert calls["this.x"] == ("Svc.run", B_THIS, None)


def test_jsx_components_are_calls_and_intrinsic_tags_are_not() -> None:
    f = extract_source("""
import { Item } from "./item";
export function List() {
  return <div><Item.Row onClick={() => go()} /><Card /></div>;
}
""", "list.tsx")
    jsx = sorted(".".join(c.path) for c in f.calls if c.kind == "jsx")
    assert jsx == ["Card", "Item.Row"]
    assert any(c.path == ("go",) and c.scope == "List" for c in f.calls)


def test_imports_and_exports() -> None:
    f = extract_source("""
import Def, { a, b as c } from "./m";
import * as ns from "../n";
import x = require("./r");
import "./side";
const { r1, r2: alias } = require("./q");
const lazy = () => import("./lazy");
export { y, z as w } from "./y";
export * from "./all";
export * as allNs from "./all2";
export { c as see };
export default Def;
""")
    imports = {(i.specifier, i.kind, i.local, i.imported) for i in f.imports}
    assert ("./m", "static", "Def", "default") in imports
    assert ("./m", "static", "c", "b") in imports
    assert ("../n", "static", "ns", "*") in imports
    assert ("./r", "static", "x", "*") in imports
    assert ("./side", "side_effect", "", "") in imports
    assert ("./q", "require", "alias", "r2") in imports
    assert ("./lazy", "dynamic", "", "") in imports
    assert set(f.exports) == {
        TsExport("y", specifier="./y", imported="y"),
        TsExport("w", specifier="./y", imported="z"),
        TsExport("*", specifier="./all", imported="*"),
        TsExport("allNs", specifier="./all2", imported="*"),
        TsExport("see", local="c"),
        TsExport("default", local="Def"),
    }


def test_export_type_star_is_rewritten_without_moving_lines() -> None:
    src = b'export type * from "./types";\nexport type * as T from "./t";\n'
    out = preprocess(src)
    assert len(out) == len(src) and out.count(b"\n") == src.count(b"\n")
    f = extract_source(src.decode())
    assert not f.has_error
    assert {e.exported for e in f.exports} == {"*", "T"}


# --- bài test ảo ----------------------------------------------------------------------------


def test_virtual_test_nodes_hooks_and_fixtures() -> None:
    f = extract_source("""
describe("Cart", () => {
  beforeEach(() => { seed(); });
  it("adds", () => { add(); });
  it("adds", () => {});
  describe("when :: empty", () => {
    afterEach(() => {});
    test.each([1, 2])("total %i", (n) => { total(n); });
    it(`title ${x}`, () => {});
    test("steps", async () => { await test.step("one", async () => { step(); }); });
  });
});
it.only("top", () => {});
""", "cart.test.ts", is_test_file=True)
    tests = [d.qualname for d in f.defs if d.form == F_TEST]
    assert tests == ["Cart > adds", "Cart > adds #2", "Cart > when : empty > total %i",
                     "Cart > when : empty > test@4", "Cart > when : empty > steps", "top"]
    hooks = [d.qualname for d in f.defs if d.form == F_HOOK]
    assert hooks == ["Cart > beforeEach", "Cart > when : empty > afterEach"]
    assert all(d.parent is None for d in f.defs if d.form in (F_TEST, F_HOOK))
    scopes = {c.path[0]: c.scope for c in f.calls if c.path}
    assert scopes["seed"] == "Cart > beforeEach"
    assert scopes["add"] == "Cart > adds"
    assert scopes["total"] == "Cart > when : empty > total %i"
    assert scopes["step"] == "Cart > when : empty > steps"  # test.step không tách node
    uses = set(f.fixture_uses)
    assert ("Cart > adds", "Cart > beforeEach") in uses
    assert ("Cart > when : empty > total %i", "Cart > beforeEach") in uses
    assert ("Cart > when : empty > total %i", "Cart > when : empty > afterEach") in uses
    assert ("Cart > adds", "Cart > when : empty > afterEach") not in uses
    assert not any(t == "top" for t, _ in uses)


def test_it_outside_test_files_is_a_plain_call() -> None:
    f = extract_source('it("x", () => { go(); });', "helpers.ts")
    assert not any(d.form == F_TEST for d in f.defs)
    assert {c.path for c in f.calls} == {("it",), ("go",)}


@pytest.mark.parametrize(("path", "expected"), [
    ("src/cart.test.ts", True),
    ("src/Cart.spec.tsx", True),
    ("test/app.e2e-spec.ts", True),
    ("lib/router_test.js", True),
    ("cypress/support/commands.ts", True),
    ("src/__tests__/util.ts", True),
    ("e2e/login.ts", True),
    ("src/cart.cy.ts", True),
    ("src/testing.ts", False),
    ("src/contest.ts", False),
    ("tests/fixtures/repo/a.test.ts", False),
    ("src/a.test.py", False),
])
def test_ts_test_file_names(path: str, expected: bool) -> None:
    assert is_ts_test_file(path) is expected


# --- resolve module -------------------------------------------------------------------------


def test_strip_jsonc_keeps_strings() -> None:
    text = '{\n  // comment\n  "a": "http://x/*y*/", /* b */ "c": [1, 2,],\n}'
    assert parse_jsonc(text.encode()) == {"a": "http://x/*y*/", "c": [1, 2]}
    assert strip_jsonc('"a\\"//b"') == '"a\\"//b"'


def test_module_resolution_order() -> None:
    files = {"src/a.ts", "src/b.tsx", "src/lib/index.ts", "src/esm.ts", "app/web/src/x.ts",
             "src/util.js"}
    configs: dict[str, dict[str, Any]] = {
        "tsconfig.base.json": {"compilerOptions": {"baseUrl": ".",
                                                   "paths": {"@/*": ["src/*"],
                                                             "#lib": ["src/lib"]}}},
        "tsconfig.json": {"extends": "./tsconfig.base", "compilerOptions": {"strict": True}},
        "app/web/tsconfig.json": {"compilerOptions": {"paths": {"~/*": ["./src/*"]}}},
    }
    r = ModuleResolver(files, configs)
    assert r.resolve("src/a.ts", "./b").path == "src/b.tsx"
    assert r.resolve("src/a.ts", "./lib").path == "src/lib/index.ts"
    assert r.resolve("src/a.ts", "./esm.js").path == "src/esm.ts"  # quy ước ESM của TS
    assert r.resolve("src/a.ts", "./util.js").path == "src/util.js"
    assert r.resolve("src/a.ts", "./missing").kind == MISSING
    assert r.resolve("src/a.ts", "../../outside").kind == MISSING
    assert r.resolve("src/a.ts", "@/b").path == "src/b.tsx"  # paths qua extends
    assert r.resolve("src/a.ts", "#lib").path == "src/lib/index.ts"
    assert r.resolve("src/a.ts", "src/a").path == "src/a.ts"  # baseUrl
    assert r.resolve("app/web/src/x.ts", "~/x").path == "app/web/src/x.ts"  # tsconfig gần nhất
    assert r.resolve("app/web/src/x.ts", "@/b").kind == MOD_EXTERNAL  # không theo tsconfig gốc
    react = r.resolve("src/a.ts", "@tanstack/react-query/devtools")
    assert (react.kind, react.package) == (MOD_EXTERNAL, "@tanstack/react-query")
    assert r.resolve("src/a.ts", "node:fs").kind == MOD_EXTERNAL
    assert r.resolve("src/a.ts", "path").package == "path"
    assert r.resolve("src/a.ts", "./b").kind == IN_REPO


# --- đồ thị đầy đủ --------------------------------------------------------------------------

FILES = {
    "tsconfig.json": """{
  // alias của dự án
  "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["src/*"] }, },
}""",
    "src/models/base.ts": """
export class Base {
  constructor(public id: string) {}
  describe() { return this.id; }
}
""",
    "src/models/order.ts": """
import { Base } from "./base";
export interface Priced { price(): number }
export class Order extends Base implements Priced {
  constructor(id: string) { super(id); }
  price() { return this.describe().length; }
  label() { return super.describe(); }
}
""",
    "src/models/index.ts": """
export * from "./order";
export { Base as Root } from "./base";
""",
    "src/services/format.ts": """
export function money(v: number) { return v.toFixed(2); }
export default function slug(s: string) { return s; }
export const memoized = memo(() => 1);
""",
    "src/services/checkout.ts": """
import { Order, Root } from "@/models";
import * as fmt from "./format";
import slug from "./format";
import { useQuery } from "@tanstack/react-query";
import { memoized } from "./format";

export function checkout(raw: { id: string }) {
  const order = new Order(raw.id);
  new Root("x");
  fmt.money(order.price());
  slug("a");
  useQuery();
  memoized();
  console.log(raw);
  return validate(order);
}
function validate(o: Order) { return o; }
""",
    "src/ui/Cart.tsx": """
import { checkout } from "../services/checkout";
import { Button } from "./Button";
export function Cart() {
  return <section><Button onClick={() => checkout({ id: "1" })} /></section>;
}
""",
    "src/ui/Button.jsx": """
export function Button(props) { return <button>{props.label}</button>; }
""",
    "src/ui/Cart.test.tsx": """
import { Cart } from "./Cart";
import { checkout } from "../services/checkout";
describe("Cart", () => {
  beforeEach(() => { checkout({ id: "seed" }); });
  it("renders", () => { render(<Cart />); });
});
""",
    "src/types/global.d.ts": "declare function fromTypes(): void;\n",
    "dist/bundle.js": "export function built() {}\n",
    "src/vendor/lib.min.js": "function minified() {}\n",
}


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def graph(tmp_path_factory: pytest.TempPathFactory) -> Graph:
    return analyze(_write(tmp_path_factory.mktemp("tsrepo"), FILES), name="tsrepo")


def _edges(graph: Graph, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in graph.edges if e.kind == kind}


def test_files_and_skips(graph: Graph) -> None:
    files = {n.id for n in graph.nodes if n.kind == "file"}
    assert "src/types/global.d.ts" not in files
    assert "dist/bundle.js" not in files
    assert "src/vendor/lib.min.js" not in files
    assert "tsconfig.json" not in files
    assert graph.stats["files_by_language"] == {"javascript": 1, "typescript": 7}


def test_calls_resolve_through_imports_reexports_and_classes(graph: Graph) -> None:
    calls = _edges(graph, CALLS)
    co = "src/services/checkout.ts::checkout"
    assert (co, "src/models/order.ts::Order.constructor") in calls  # alias + export *
    assert (co, "src/models/base.ts::Base.constructor") in calls  # export { Base as Root }
    assert (co, "src/services/format.ts::money") in calls  # ns.f()
    assert (co, "src/services/format.ts::slug") in calls  # default import
    assert (co, "src/services/checkout.ts::validate") in calls  # scope
    order = "src/models/order.ts::Order"
    assert (f"{order}.constructor", "src/models/base.ts::Base.constructor") in calls  # super()
    assert (f"{order}.price", "src/models/base.ts::Base.describe") in calls  # kế thừa
    assert (f"{order}.label", "src/models/base.ts::Base.describe") in calls  # super.m()
    # `order.price()`: kiểu của `order` lấy từ `new Order(...)` (giai đoạn 2, medium).
    edge = next(e for e in graph.edges if (e.source, e.target) == (co, f"{order}.price"))
    assert edge.confidence == "medium"


def test_jsx_and_callbacks(graph: Graph) -> None:
    calls = _edges(graph, CALLS)
    assert ("src/ui/Cart.tsx::Cart", "src/ui/Button.jsx::Button") in calls
    assert ("src/ui/Cart.tsx::Cart", "src/services/checkout.ts::checkout") in calls
    edge = next(e for e in graph.edges
                if (e.source, e.target) == ("src/ui/Cart.tsx::Cart", "src/ui/Button.jsx::Button"))
    assert edge.confidence == "high"


def test_tests_and_fixtures(graph: Graph) -> None:
    test_id = "src/ui/Cart.test.tsx::Cart > renders"
    hook_id = "src/ui/Cart.test.tsx::Cart > beforeEach"
    nodes = {n.id: n for n in graph.nodes}
    assert nodes[test_id].is_test and nodes[test_id].parent == "src/ui/Cart.test.tsx"
    assert not nodes[hook_id].is_test
    assert (test_id, hook_id) in _edges(graph, USES_FIXTURE)
    assert (test_id, "src/ui/Cart.tsx::Cart") in _edges(graph, CALLS)
    assert (hook_id, "src/services/checkout.ts::checkout") in _edges(graph, CALLS)


def test_imports_and_inherits(graph: Graph) -> None:
    imports = _edges(graph, IMPORTS)
    assert ("src/services/checkout.ts", "src/models/index.ts") in imports  # tới barrel
    assert ("src/models/index.ts", "src/models/order.ts") in imports
    assert ("src/services/checkout.ts", "src/services/format.ts") in imports
    assert ("src/ui/Cart.tsx", "src/ui/Button.jsx") in imports
    assert not any(t.startswith("@") for _, t in imports)
    assert _edges(graph, INHERITS) == {
        ("src/models/order.ts::Order", "src/models/base.ts::Base"),
        ("src/models/order.ts::Order", "src/models/order.ts::Priced"),
    }


def test_resolution_counts(graph: Graph) -> None:
    by_via = graph.stats["calls_by_via"]
    by_reason = graph.stats["calls_by_reason"]
    assert by_via["global"] >= 1  # console.log, render, describe không tính (cấu trúc test)
    assert by_via["import_external"] == 1  # useQuery
    assert by_via["jsx"] == 2  # <Button>, <Cart>
    # Giai đoạn 3: `memoized = memo(() => 1)` là FUNCTION (T11), `v.toFixed()` với `v: number`
    # là external `builtin` (T10).
    assert by_reason.get("value_export", 0) == 0
    assert by_reason.get("unknown_receiver", 0) == 0
    assert by_via["builtin"] == 1  # v.toFixed()
    assert by_via["assigned"] == 1  # order.price()


def test_resolver_kinds_for_single_calls(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "a.ts": """
import React from "react";
import { missing } from "./nope";
import { ghost } from "./b";
class View extends React.Component { run() { this.setState({}); } }
class Plain { run() { this.nothing(); } }
missing(); ghost();
""",
        "b.ts": "export const other = 1;\n",
    }))
    s = g.stats
    # Lớp cha ngoài repo: method không có trong class được coi là kế thừa từ ngoài.
    assert s["calls"][EXTERNAL] == 1 and s["calls_by_via"] == {"inherited_external": 1}
    assert s["calls"][RESOLVED] == 0
    assert s["calls"][UNRESOLVED] == 3
    assert s["calls_by_reason"] == {"missing_module": 1, "unknown_export": 1,
                                    "unknown_method": 1}
