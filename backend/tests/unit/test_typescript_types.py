"""TypeScript/JavaScript giai đoạn 2: suy kiểu receiver, gọi qua interface, REFERENCES và điểm
vào NestJS/Next.js.

Giá trị mong đợi suy ra từ mã nguồn mẫu bên dưới, không chép từ kết quả chạy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from explorer.analysis import CALLS, REFERENCES, Graph, analyze
from explorer.analysis.entry_points import entry_decorator_for, ts_entry_decorator
from explorer.analysis.parsing.typescript import extract_source


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _call_edges(graph: Graph) -> dict[tuple[str, str], str | None]:
    return {(e.source, e.target): e.confidence for e in graph.edges if e.kind == CALLS}


# --- trích xuất kiểu ------------------------------------------------------------------------


def test_receiver_types_are_recorded() -> None:
    f = extract_source("""
function run(a: Svc, b: Svc | null | undefined, c: Svc | Other, d: ns.Svc<T>, e: string[]) {
  const x = new Svc();
  const y = load() as Svc;
  let z: Svc;
  a.go(); b.go(); c.go(); d.go(); e.map(String); x.go(); y.go(); z.go(); new Svc().go();
  x.inner.go();
}
""")
    got = {".".join(c.path) or "new." + c.name: (c.recv_type, c.recv_via)
           for c in f.calls if c.name == "go" or c.path[-1:] == ("map",)}
    assert got == {
        "a.go": ("Svc", "annotation"),
        "b.go": ("Svc", "annotation"),  # bỏ null/undefined
        "c.go": ("", ""),  # union hai kiểu: không biết
        "d.go": ("ns.Svc", "annotation"),
        "e.map": ("Array", "annotation"),  # giai đoạn 3: kiểu dựng sẵn (T10)
        "x.go": ("Svc", "assigned"),
        "y.go": ("Svc", "annotation"),
        "z.go": ("Svc", "annotation"),
        "new.go": ("Svc", "assigned"),
        "x.inner.go": ("", ""),
    }


def test_conflicting_declarations_forget_the_type() -> None:
    f = extract_source("""
function run(flag: boolean) {
  if (flag) { var s = new A(); } else { var s = new B(); }
  s.go();
}
""")
    call = next(c for c in f.calls if c.name == "go")
    assert call.recv_type == ""


def test_class_fields_and_constructor_parameter_properties() -> None:
    f = extract_source("""
class C {
  private repo: Repo;
  cache = new Cache();
  static shared: Shared;
  plain = 1;
  constructor(private readonly users: UsersService, public log: Logger, other: Other) {}
}
""")
    cls = next(d for d in f.defs if d.qualname == "C")
    assert cls.fields == {
        "repo": ("Repo", "annotation"),
        "cache": ("Cache", "assigned"),
        "plain": ("number", "assigned"),  # giai đoạn 3: literal (T10)
        "users": ("UsersService", "annotation"),
        "log": ("Logger", "annotation"),
    }


def test_references_are_recorded_for_function_names_only() -> None:
    f = extract_source("""
export function List({ items }: Props) {
  const handle = () => {};
  items.map(fmt);
  setTimeout(this.tick, 10);
  return <Row onClick={handle} onHover={() => go()} label={items.length} />;
}
""", "list.tsx")
    assert sorted(".".join(r.path) for r in f.refs) == ["fmt", "handle", "items.length",
                                                        "this.tick"]


# --- resolve có kiểu ------------------------------------------------------------------------

NEST = {
    "src/users/users.service.ts": """
import { Injectable } from "@nestjs/common";
import { InjectRepository } from "@nestjs/typeorm";
import { Repository } from "typeorm";
import { User } from "./user.entity";

@Injectable()
export class UsersService {
  constructor(@InjectRepository(User) private readonly repo: Repository<User>) {}
  find(id: string) { return this.repo.findOne({ where: { id } }); }
}
""",
    "src/users/user.entity.ts": "export class User { id!: string; }\n",
    "src/users/users.controller.ts": """
import { Controller, Get, Param } from "@nestjs/common";
import { UsersService } from "./users.service";
import type { Audit } from "../audit/audit";

@Controller("users")
export class UsersController {
  constructor(private readonly users: UsersService, private audit: Audit) {}
  @Get(":id") one(@Param("id") id: string) { this.audit.record(id); return this.users.find(id); }
  helper() {}
}
""",
    "src/audit/audit.ts": """
export interface Audit { record(id: string): void }
export class DbAudit implements Audit { record(id: string) {} }
""",
    "src/store/store.ts": """
export interface Store { save(): void; load(): void }
export class MemoryStore implements Store { save() {} load() {} }
export class FileStore implements Store { save() {} }
export interface Orphan { run(): void }
export function use(s: Store, o: Orphan, m: Map<string, Store>) {
  s.save();
  o.run();
  m.get("x");
}
""",
    "src/base/base.ts": """
import { Logger } from "./logger";
export class BaseService { protected log: Logger = new Logger(); }
export class ChildService extends BaseService { run() { this.log.info(); } }
""",
    "src/base/logger.ts": "export class Logger { info() {} }\n",
}


@pytest.fixture(scope="module")
def nest(tmp_path_factory: pytest.TempPathFactory) -> Graph:
    return analyze(_write(tmp_path_factory.mktemp("nest"), NEST), name="nest")


def test_dependency_injection_and_field_types(nest: Graph) -> None:
    edges = _call_edges(nest)
    one = "src/users/users.controller.ts::UsersController.one"
    assert edges[(one, "src/users/users.service.ts::UsersService.find")] == "medium"
    # Field lớp cha có kiểu: `this.log.info()` trong lớp con.
    assert edges[("src/base/base.ts::ChildService.run",
                  "src/base/logger.ts::Logger.info")] == "medium"
    # Kiểu từ package ngoài (`Repository` của typeorm): external, không có cạnh.
    assert not any(s == "src/users/users.service.ts::UsersService.find" for s, _ in edges)
    assert nest.stats["calls_by_via"]["annotation"] == 2


def test_calls_through_interfaces(nest: Graph) -> None:
    edges = _call_edges(nest)
    one = "src/users/users.controller.ts::UsersController.one"
    # Một class implements (`import type` vẫn dùng được để tìm kiểu).
    assert edges[(one, "src/audit/audit.ts::DbAudit.record")] == "medium"
    use = "src/store/store.ts::use"
    # Hai class implements: ambiguous, mỗi ứng viên một cạnh mức low.
    assert edges[(use, "src/store/store.ts::MemoryStore.save")] == "low"
    assert edges[(use, "src/store/store.ts::FileStore.save")] == "low"
    by_via = nest.stats["calls_by_via"]
    assert by_via["interface"] == 2
    by_reason = nest.stats["calls_by_reason"]
    assert by_reason["no_implementation"] == 1  # o.run()
    # m.get(): `Map` là kiểu dựng sẵn, external `builtin` (giai đoạn 3, T10).
    assert by_reason.get("unknown_receiver", 0) == 0
    assert by_via["builtin"] == 1


def test_entry_decorators_for_nest(nest: Graph) -> None:
    nodes = {n.id: n for n in nest.nodes}
    one = nodes["src/users/users.controller.ts::UsersController.one"]
    helper = nodes["src/users/users.controller.ts::UsersController.helper"]
    assert entry_decorator_for(one.path, one.decorators) == "Get"
    assert entry_decorator_for(helper.path, helper.decorators) is None
    assert ts_entry_decorator(["ApiProperty", "UseGuards"]) is None
    assert ts_entry_decorator(["Nest.Post"]) == "Nest.Post"


def test_references_edges(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "src/fmt.ts": "export function fmt(x: number) { return String(x); }\n",
        "src/List.tsx": """
import { fmt } from "./fmt";
export function List(props: { items: number[] }) {
  const handle = () => {};
  props.items.map(fmt);
  return <ul onClick={handle} title={props.title}></ul>;
}
export class Timer { start() { setTimeout(this.tick, 1); } tick() {} }
""",
    }))
    refs = {(e.source, e.target) for e in g.edges if e.kind == REFERENCES}
    assert refs == {
        ("src/List.tsx::List", "src/fmt.ts::fmt"),
        ("src/List.tsx::List", "src/List.tsx::List.handle"),
        ("src/List.tsx::Timer.start", "src/List.tsx::Timer.tick"),
    }


def test_references_in_any_value_position(tmp_path: Path) -> None:
    """Mọi lần nhắc tới hàm mà không gọi thành REFERENCES: giá trị của object literal
    (`queryFn: api.me`, `{ reset }`), nhánh của `cond ? f : g`, phép gán, phần tử mảng. Giá trị
    không phải hàm (`count: total`), hàm không được nhắc tới (`api.repos`), tên trong import và
    thẻ JSX (`<Card>...</Card>` là lời gọi, không phải REFERENCES) thì không."""
    g = analyze(_write(tmp_path, {
        "src/api.ts": """
export const api = {
  me: () => fetch("/me"),
  repos: () => fetch("/repos"),
};
export function fetchLatest() { return 1; }
export function spare() { return 2; }
export function listed() { return 3; }
export function Card() { return null; }
""",
        "src/Page.tsx": """
import { api, fetchLatest, spare, listed, Card } from "./api";
export function usePanZoom() {
  const reset = () => {};
  const onDown = () => {};
  return { reset, onDown: onDown };
}
export function Page(props: { ok: boolean }) {
  const renew = () => {};
  const total = 3;
  useQuery({ queryKey: ["me"], queryFn: api.me, count: total });
  useQuery({ queryFn: fetchLatest });
  const pick = spare;
  const all = [listed];
  return <Card onRenew={props.ok ? renew : undefined}></Card>;
}
""",
    }))
    refs = {(e.source, e.target) for e in g.edges if e.kind == REFERENCES}
    assert refs == {
        ("src/Page.tsx::Page", "src/api.ts::api.me"),
        ("src/Page.tsx::Page", "src/api.ts::fetchLatest"),
        ("src/Page.tsx::Page", "src/api.ts::spare"),
        ("src/Page.tsx::Page", "src/api.ts::listed"),
        ("src/Page.tsx::Page", "src/Page.tsx::Page.renew"),
        ("src/Page.tsx::usePanZoom", "src/Page.tsx::usePanZoom.reset"),
        ("src/Page.tsx::usePanZoom", "src/Page.tsx::usePanZoom.onDown"),
    }


def test_next_entries_only_inside_next_projects(tmp_path: Path) -> None:
    g = analyze(_write(tmp_path, {
        "apps/web/next.config.mjs": "export default {};\n",
        "apps/web/src/app/page.tsx": "export default function Home() { return null; }\n"
                                     "function unused() {}\n",
        "apps/web/src/app/api/users/route.ts": "export async function GET() {}\n"
                                               "export function helper() {}\n",
        "apps/web/pages/about.tsx": "const About = () => null;\nexport default About;\n",
        "apps/web/middleware.ts": "export function middleware() {}\n",
        "apps/spa/src/pages/Login.tsx": "export default function Login() { return null; }\n",
    }))
    entries = {n.id: entry_decorator_for(n.path, n.decorators) for n in g.nodes
               if n.kind == "function"}
    assert entries == {  # next.config.mjs export một object, không có node hàm
        "apps/web/src/app/page.tsx::Home": "next:page",
        "apps/web/src/app/page.tsx::unused": None,
        "apps/web/src/app/api/users/route.ts::GET": "next:route",
        "apps/web/src/app/api/users/route.ts::helper": None,
        "apps/web/pages/about.tsx::About": "next:pages",
        "apps/web/middleware.ts::middleware": "next:middleware",
        "apps/spa/src/pages/Login.tsx::Login": None,  # không có next.config: không phải Next.js
    }
