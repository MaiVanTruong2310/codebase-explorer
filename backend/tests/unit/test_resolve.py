"""Port từ spike/week1-treesitter/tests/test_resolve.py."""

from explorer.analysis.parsing.python import FileResult, extract_source
from explorer.analysis.resolve import (
    AMBIGUOUS,
    EXTERNAL,
    LOW,
    MEDIUM,
    RESOLVED,
    UNRESOLVED,
    Resolution,
    confidence,
    resolve_all,
)

FILES = {
    "app/__init__.py": "from .core import Engine\n",
    "app/core.py": '''
import os
from .util import helper

class Base:
    def start(self):
        return self.run()

    def run(self):
        return 1

class Engine(Base):
    def run(self):
        helper()
        os.path.join("a", "b")
        len([])
        super().run()
        self.start()
        self.missing()
        return self.items.append(1)

def make():
    return Engine()
''',
    "app/util.py": '''
def helper():
    def inner():
        pass
    inner()
    return save()

class A:
    def save(self):
        pass

class B:
    def save(self):
        pass
''',
    "scripts/main.py": '''
import app
from app import Engine
from app.core import make

def main(callback):
    Engine()
    app.Engine()
    make()
    callback()
    obj.save()
    totally_unknown()
''',
}


def _resolve() -> dict[tuple[str, str], Resolution]:
    files: list[FileResult] = [extract_source(src, path) for path, src in FILES.items()]
    _, rows = resolve_all(files)
    out: dict[tuple[str, str], Resolution] = {}
    for fr, call, res in rows:
        out[(call.caller_id, ".".join(call.chain) or "<dynamic>")] = res
    return out


def test_self_and_super_and_inheritance() -> None:
    r = _resolve()
    assert r[("app.core.Engine.run", "run")].callee_id == "app.core.Base.run"  # super()
    assert r[("app.core.Engine.run", "self.start")].callee_id == "app.core.Base.start"
    assert r[("app.core.Base.start", "self.run")].via == "self"
    # self.missing không có trong MRO, không có method trùng tên: unresolved
    assert r[("app.core.Engine.run", "self.missing")].kind == UNRESOLVED


def test_imports_external_builtin() -> None:
    r = _resolve()
    helper = r[("app.core.Engine.run", "helper")]
    assert (helper.kind, helper.callee_id, helper.via) == (RESOLVED, "app.util.helper", "import")
    ext = r[("app.core.Engine.run", "os.path.join")]
    assert (ext.kind, ext.external_root) == (EXTERNAL, "os")
    assert r[("app.core.Engine.run", "len")].via == "builtin"
    assert r[("app.core.Engine.run", "self.items.append")].via == "builtin_method"


def test_reexport_through_package_init() -> None:
    r = _resolve()
    assert r[("scripts.main.main", "Engine")].callee_id == "app.core.Engine"
    assert r[("scripts.main.main", "app.Engine")].callee_id == "app.core.Engine"
    assert r[("scripts.main.main", "make")].callee_id == "app.core.make"


def test_scope_name_lookup_and_ambiguity() -> None:
    r = _resolve()
    assert r[("app.util.helper", "inner")].via == "scope"
    assert r[("app.util.helper", "inner")].callee_id == "app.util.helper.inner"
    # save() không định nghĩa ở cấp module; chỉ có method A.save và B.save
    assert r[("app.util.helper", "save")].kind == UNRESOLVED
    amb = r[("scripts.main.main", "obj.save")]
    assert amb.kind == AMBIGUOUS
    assert amb.candidates == ["app.util.A.save", "app.util.B.save"]


def test_unresolved_reasons() -> None:
    r = _resolve()
    assert r[("scripts.main.main", "callback")].reason == "local_variable"
    assert r[("scripts.main.main", "totally_unknown")].reason == "no_definition"


def test_nested_function_sees_sibling_but_not_shadowed_names() -> None:
    src = '''
def run():
    pass

def outer(callback):
    run = make_runner()
    def helper():
        pass
    def inner():
        helper()
        callback()
        run()
    inner()
'''
    _, rows = resolve_all([extract_source(src, "mod.py")])
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    # hàm lồng cùng cấp trong `outer`: tìm qua phạm vi bao ngoài
    sibling = r[("mod.outer.inner", "helper")]
    assert (sibling.kind, sibling.via, sibling.callee_id) == (RESOLVED, "scope",
                                                              "mod.outer.helper")
    # tham số của hàm bao ngoài vẫn là biến, không resolve được tĩnh
    assert r[("mod.outer.inner", "callback")].reason == "local_variable"
    # biến cục bộ của `outer` che hàm `run` cấp module
    assert r[("mod.outer.inner", "run")].reason == "local_variable"


def test_calling_object_made_by_external_library() -> None:
    src = '''
from contextvars import ContextVar
from sqlalchemy.orm import sessionmaker

SessionLocal = sessionmaker(bind=None)
handler_factory = build()
progress = ContextVar("progress")

class Reader:
    def close(self):
        pass

def build():
    return Reader

def get_db():
    db = SessionLocal()
    db.close()

def local_factory():
    make = sessionmaker()
    make().close()

def other():
    h = handler_factory()
    h.close()
    mystery()

def notify():
    callback = progress.get()
    callback()
'''
    _, rows = resolve_all([extract_source(src, "app/db.py")])
    r = {(call.caller_id.rsplit(".", 1)[-1], ".".join(call.chain)): res for _, call, res in rows}
    # Gọi object tạo từ sessionmaker (thư viện ngoài): kết quả cũng là của sqlalchemy.
    session = r[("get_db", "SessionLocal")]
    assert (session.kind, session.via, session.external_root) == (EXTERNAL, "assigned",
                                                                  "sqlalchemy")
    close = r[("get_db", "db.close")]
    assert (close.kind, close.external_root) == (EXTERNAL, "sqlalchemy")  # không nối Reader.close
    # Biến cục bộ gán từ thư viện ngoài, gọi nối tiếp `make().close()`.
    chained = r[("local_factory", "close")]
    assert (chained.kind, chained.via, chained.external_root) == (EXTERNAL, "receiver",
                                                                  "sqlalchemy")
    # Gán từ hàm trong repo: không biết kiểu trả về, giữ cách đoán theo tên như trước.
    assert r[("other", "handler_factory")].reason == "no_definition"
    guessed = r[("other", "h.close")]
    assert (guessed.kind, guessed.via, guessed.callee_id) == (RESOLVED, "name",
                                                              "app.db.Reader.close")
    assert r[("other", "mystery")].reason == "no_definition"
    # Hàm lấy ra từ ContextVar có thể là hàm của repo: vẫn là gọi qua biến, không phải external.
    assert r[("notify", "callback")].reason == "local_variable"


def test_literal_assignment_types() -> None:
    src = ('d = {}\ndc = {k: 1 for k in x}\nl = []\ns = {1}\nt = 1, 2\ni = 3\nf = 1.5\n'
           'u = "a"\nb = b"a"\nrb = rb"a"\nfs = f"{i}"\ncs = "a" "b"\nn = None\n')
    lit = {k: v.literal for k, v in extract_source(src, "m.py").assignments["m"].items()}
    assert lit == {"d": "dict", "dc": "dict", "l": "list", "s": "set", "t": "tuple", "i": "int",
                   "f": "float", "u": "str", "b": "bytes", "rb": "bytes", "fs": "str",
                   "cs": "str"}  # `n = None` không ghi


def test_method_on_literal_variable_is_builtin() -> None:
    files = [
        extract_source('''
SETTINGS = {}
engine_kwargs = {}
engine_kwargs.update(pool=1)

def update(**kw):  # trùng tên method của dict: `SETTINGS.update` không được trỏ vào đây
    pass

class Client:
    def update(self):
        pass
    def append(self):
        pass

class Repo:
    def save(self):
        pass

def run(x):
    items = []
    items.append(x)
    cache = {}
    obj = cache.get(x)
    obj.save()
    later = {}
    later = Repo()
    later.save()
''', "app/cfg.py"),
        extract_source("from app.cfg import SETTINGS\nSETTINGS.update(a=1)\n", "app/use.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    for key in [("app.cfg", "engine_kwargs.update"), ("app.cfg.run", "items.append"),
                ("app.use", "SETTINGS.update")]:  # literal ở module khác, qua import
        assert (r[key].kind, r[key].via) == (EXTERNAL, "builtin_method"), key
    # Kết quả `cache.get()` có thể là object của repo: không suy tiếp, đoán theo tên như cũ.
    guessed = r[("app.cfg.run", "obj.save")]
    assert (guessed.kind, guessed.via, guessed.callee_id) == (RESOLVED, "name",
                                                              "app.cfg.Repo.save")
    # Phép gán sau cùng thắng: `later` là Repo.
    assert r[("app.cfg.run", "later.save")].callee_id == "app.cfg.Repo.save"
    assert r[("app.cfg.run", "later.save")].via == "assigned"


def test_local_name_shadows_outer_assignment() -> None:
    src = '''
from sqlalchemy.orm import sessionmaker

state = {}
SessionLocal = sessionmaker()

class Repo:
    def save(self):
        pass

def by_param(state, SessionLocal):
    state.save()
    SessionLocal()

def by_loop(rows):
    for state in rows:
        state.save()

def by_with(ctx):
    with ctx as state:
        state.save()

def no_shadow():
    state.update()
'''
    _, rows = resolve_all([extract_source(src, "m.py")])
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    # Tên bị che trong hàm: không lấy kiểu `dict` của biến cấp module, đoán theo tên như cũ.
    for scope in ("m.by_param", "m.by_loop", "m.by_with"):
        assert r[(scope, "state.save")].callee_id == "m.Repo.save", scope
    assert r[("m.by_param", "SessionLocal")].reason == "local_variable"
    # Không bị che: vẫn là dict của module.
    assert r[("m.no_shadow", "state.update")].via == "builtin_method"


def test_staticmethod_first_param_is_not_self() -> None:
    src = '''
class Store:
    def get(self):
        pass

    def run(self):
        self.get()

    @classmethod
    def make(cls):
        cls.get()

    @staticmethod
    def load(data):
        data.get()
'''
    _, rows = resolve_all([extract_source(src, "m.py")])
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    assert (r[("m.Store.run", "self.get")].via, r[("m.Store.run", "self.get")].callee_id) == (
        "self", "m.Store.get")
    assert r[("m.Store.make", "cls.get")].via == "self"  # classmethod: cls vẫn là class
    # staticmethod: `data` là tham số thường, không suy là Store. Chỉ đoán theo tên, và vì
    # `get` trùng method của dict nên tin cậy thấp (trước đây: via=self, tin cậy cao).
    static = r[("m.Store.load", "data.get")]
    assert (static.via, static.shadows_builtin) == ("name", True)


def test_stdlib_name_not_matched_to_internal_module() -> None:
    files = [extract_source("def getLogger():\n    pass\n", "proj/logging.py"),
             extract_source("import logging\nlogging.getLogger()\n", "proj/main.py")]
    _, rows = resolve_all(files)
    assert rows[0][2].kind == EXTERNAL


def test_light_type_inference_from_assignments() -> None:
    files = [
        extract_source('''
import argparse
from rich.console import Console
from sqlalchemy import select

console = Console()

class Repo:
    def save(self):
        pass

class Other:
    def save(self):
        pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--x")
    console.print("hi")
    repo = Repo()
    repo.save()
    Repo().save()
    select(1).where(2)
''', "app/cli.py"),
        extract_source("class ConflictException(Exception):\n    pass\n"
                       "ConflictError = ConflictException\n", "app/errors.py"),
        extract_source("from app.errors import ConflictError\nConflictError()\n", "app/use.py"),
    ]
    _, rows = resolve_all(files)
    r = {".".join(call.chain): res for _, call, res in rows}
    assert (r["parser.add_argument"].kind, r["parser.add_argument"].via) == (EXTERNAL, "assigned")
    assert r["parser.add_argument"].external_root == "argparse"
    assert (r["console.print"].kind, r["console.print"].external_root) == (EXTERNAL, "rich")
    assert r["repo.save"].callee_id == "app.cli.Repo.save"
    assert r["save"].callee_id == "app.cli.Repo.save"  # Repo().save(): via receiver
    assert r["save"].via == "receiver"
    assert (r["where"].kind, r["where"].external_root) == (EXTERNAL, "sqlalchemy")
    assert r["ConflictError"].callee_id == "app.errors.ConflictException"


def test_reexport_same_name_as_submodule() -> None:
    """R1 Scenario 1: Re-export trùng tên submodule phải resolve thành công."""
    files = [
        extract_source("from .sub import sub\n", "pkg/__init__.py"),
        extract_source("def sub():\n    pass\n", "pkg/sub.py"),
        extract_source("from pkg import sub\n\ndef run():\n    sub()\n", "caller.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("caller.run", "sub")]
    assert res.kind == RESOLVED
    assert res.via == "import"
    assert res.callee_id == "pkg.sub.sub"


def test_import_submodule_and_call_attribute_not_broken() -> None:
    """R1 Scenario 2: import pkg.mod rồi gọi pkg.mod.f() không bị ảnh hưởng."""
    files = [
        extract_source("", "pkg/__init__.py"),
        extract_source("def f():\n    pass\n", "pkg/mod.py"),
        extract_source("import pkg.mod\n\ndef run():\n    pkg.mod.f()\n", "caller1.py"),
        extract_source("from pkg import mod\n\ndef run():\n    mod.f()\n", "caller2.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    assert r[("caller1.run", "pkg.mod.f")].callee_id == "pkg.mod.f"
    assert r[("caller2.run", "mod.f")].callee_id == "pkg.mod.f"


def test_init_without_reexport_stays_unresolved() -> None:
    """R1 Scenario 3: __init__.py không re-export thì giữ nguyên unresolved/no_definition."""
    files = [
        extract_source("# empty __init__\n", "pkg/__init__.py"),
        extract_source("def f():\n    pass\n", "pkg/mod.py"),
        extract_source("from pkg import mod\n\ndef run():\n    mod()\n", "caller.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("caller.run", "mod")]
    assert res.kind == UNRESOLVED
    assert res.reason == "no_definition"


def test_inherited_external_class_methods_and_attributes() -> None:
    """R2 Positive: method và thuộc tính của class kế thừa lớp ngoài repo thành
    inherited_external."""
    src_models = '''
from pydantic import BaseModel
from sqlalchemy.orm import DeclarativeBase, mapped_column

class Base(DeclarativeBase):
    pass

class Node(Base):
    id = mapped_column()

class _Out(BaseModel):
    pass

class NodeOut(_Out):
    pass
'''
    src_calls = '''
from app.models import Node, NodeOut

def do_work():
    NodeOut.model_validate({"id": 1})
    Node.id.in_([1, 2, 3])
'''
    files = [extract_source(src_models, "app/models.py"), extract_source(src_calls, "app/calls.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    # 1. Pydantic Class.method (1 attribute sau class)
    pyd = r[("app.calls.do_work", "NodeOut.model_validate")]
    assert pyd.kind == EXTERNAL
    assert pyd.via == "inherited_external"

    # 2. SQLAlchemy Class.attr.method (2 attributes sau class)
    sql = r[("app.calls.do_work", "Node.id.in_")]
    assert sql.kind == EXTERNAL
    assert sql.via == "inherited_external"


def test_long_attribute_chain_internal_class_not_inherited_external() -> None:
    """R2 Negative: `Foo.helper.run()` với helper là object của class trong repo không bị gán
    external."""
    src_helper = '''
class Helper:
    def run(self):
        pass
'''
    src_models = '''
from ext_lib import ExternalBase
from app.helper import Helper

class Base(ExternalBase):
    pass

class Foo(Base):
    helper = Helper()

def local_call():
    Foo.helper.run()
    Foo.helper.non_existent()
'''
    src_imported = '''
from app.models import Foo

def remote_call():
    Foo.helper.run()
    Foo.helper.non_existent()
'''
    files = [
        extract_source(src_helper, "app/helper.py"),
        extract_source(src_models, "app/models.py"),
        extract_source(src_imported, "app/imported.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    # Neither local nor imported calls to Foo.helper.* should be marked EXTERNAL!
    for scope in ("app.models.local_call", "app.imported.remote_call"):
        for attr in ("run", "non_existent"):
            res = r[(scope, f"Foo.helper.{attr}")]
            assert res.kind != EXTERNAL, f"{scope} Foo.helper.{attr} was falsely marked EXTERNAL"


def test_parameter_annotation_resolution_and_confidence() -> None:
    """R3: resolve lời gọi theo annotation của tham số: via='annotation', confidence medium."""
    src_models = '''
class RepoScope:
    def scan(self):
        pass
'''
    src_calls = '''
from app.models import RepoScope

def do_scan(scope: RepoScope):
    scope.scan()
'''
    files = [extract_source(src_models, "app/models.py"), extract_source(src_calls, "app/calls.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("app.calls.do_scan", "scope.scan")]
    assert res.kind == RESOLVED
    assert res.via == "annotation"
    assert res.callee_id == "app.models.RepoScope.scan"
    assert confidence(res) == MEDIUM


def test_assignment_override_rule() -> None:
    """R3: Phép gán cụ thể trong thân hàm luôn ghi đè (override) type annotation."""
    src = '''
class RepoA:
    def scan(self):
        pass

class RepoB:
    def scan(self):
        pass

def run(scope: RepoA):
    scope = RepoB()
    scope.scan()
'''
    files = [extract_source(src, "app/mod.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("app.mod.run", "scope.scan")]
    assert res.kind == RESOLVED
    assert res.callee_id == "app.mod.RepoB.scan"
    assert res.via == "assigned"


def test_type_unwrapping_variants() -> None:
    """R3: Bóc tách Annotated, Optional, T | None, None | T, Mapped."""
    src = '''
from typing import Annotated, Optional
from sqlalchemy.orm import Mapped

class RepoScope:
    def scan(self):
        pass

def fn_annotated(scope: Annotated[RepoScope, "metadata"]):
    scope.scan()

def fn_optional(scope: Optional[RepoScope]):
    scope.scan()

def fn_union_right(scope: RepoScope | None):
    scope.scan()

def fn_union_left(scope: None | RepoScope):
    scope.scan()

def fn_mapped(scope: Mapped[RepoScope]):
    scope.scan()
'''
    files = [extract_source(src, "app/unwrap.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    for fn in ("fn_annotated", "fn_optional", "fn_union_right", "fn_union_left", "fn_mapped"):
        res = r[(f"app.unwrap.{fn}", "scope.scan")]
        assert res.kind == RESOLVED, f"Failed for {fn}"
        assert res.callee_id == "app.unwrap.RepoScope.scan", f"Wrong callee for {fn}"
        assert res.via == "annotation", f"Wrong via for {fn}"
        assert confidence(res) == MEDIUM


def test_module_level_alias_across_modules() -> None:
    """R3: Đi theo alias cấp module kể cả alias được import từ module khác."""
    src_deps = '''
from typing import Annotated
from sqlalchemy.orm import Session
from app.models import RepoScope

ScopeDep = Annotated[RepoScope, "scope_dep"]
SessionDep = Annotated[Session, "session_dep"]
'''
    src_models = '''
class RepoScope:
    def scan(self):
        pass
'''
    src_api = '''
from app.deps import ScopeDep, SessionDep

def handle(scope: ScopeDep, session: SessionDep):
    scope.scan()
    session.execute()
'''
    files = [
        extract_source(src_deps, "app/deps.py"),
        extract_source(src_models, "app/models.py"),
        extract_source(src_api, "app/api.py"),
    ]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    # 1. ScopeDep trỏ tới in-repo class RepoScope
    res_scope = r[("app.api.handle", "scope.scan")]
    assert res_scope.kind == RESOLVED
    assert res_scope.callee_id == "app.models.RepoScope.scan"
    assert res_scope.via == "annotation"

    # 2. SessionDep trỏ tới external type Session của sqlalchemy
    res_session = r[("app.api.handle", "session.execute")]
    assert res_session.kind == EXTERNAL
    assert res_session.via == "annotation"
    assert res_session.external_root == "sqlalchemy"


def test_union_of_two_repo_classes_ambiguous() -> None:
    """R3: X | Y gồm 2 class trong repo được đánh dấu AMBIGUOUS."""
    src = '''
class X:
    def foo(self):
        pass

class Y:
    def foo(self):
        pass

def call_foo(obj: X | Y):
    obj.foo()
'''
    files = [extract_source(src, "app/union.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("app.union.call_foo", "obj.foo")]
    assert res.kind == AMBIGUOUS
    assert res.via == "annotation"
    assert res.candidates == ["app.union.X.foo", "app.union.Y.foo"]
    assert confidence(res) == LOW


def test_nested_attribute_lookups() -> None:
    """R3: _member đi theo annotation của field lồng nhau (`scope.session.execute`,
    `pf.path.read_bytes`)."""
    src_ext = '''
from sqlalchemy.orm import Session
from pathlib import Path

class Helper:
    def execute_internal(self):
        pass

class RepoScope:
    session: Session
    helper: Helper

class PythonFile:
    path: Path

def run(scope: RepoScope, pf: PythonFile):
    scope.session.execute()
    pf.path.read_bytes()
    scope.helper.execute_internal()
'''
    files = [extract_source(src_ext, "app/nested.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    # 1. scope.session.execute -> external sqlalchemy
    res_session = r[("app.nested.run", "scope.session.execute")]
    assert res_session.kind == EXTERNAL
    assert res_session.via == "annotation"
    assert res_session.external_root == "sqlalchemy"

    # 2. pf.path.read_bytes -> external pathlib
    res_path = r[("app.nested.run", "pf.path.read_bytes")]
    assert res_path.kind == EXTERNAL
    assert res_path.via == "annotation"
    assert res_path.external_root == "pathlib"

    # 3. scope.helper.execute_internal -> in-repo class Helper.execute_internal
    res_helper = r[("app.nested.run", "scope.helper.execute_internal")]
    assert res_helper.kind == RESOLVED
    assert res_helper.via == "annotation"
    assert res_helper.callee_id == "app.nested.Helper.execute_internal"


def test_collection_limits_do_not_infer() -> None:
    """R3: list[T] và Iterator[T] không suy ra kiểu phần tử."""
    src = '''
from typing import Iterator

class RepoScope:
    def scan(self):
        pass

def process(items: list[RepoScope], it: Iterator[RepoScope]):
    items.append(1)
    items.scan()
'''
    files = [extract_source(src, "app/col.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}

    # items.append -> đoán theo method builtin
    assert r[("app.col.process", "items.append")].via in ("name", "builtin_method")
    # items.scan không suy kiểu phần tử RepoScope, nên không resolve via="annotation"
    res_scan = r[("app.col.process", "items.scan")]
    assert res_scan.via != "annotation"


def test_return_type_annotation_resolution() -> None:
    """R3: Lời gọi x = get_repo(); x.scan() suy kiểu từ return_type của get_repo()."""
    src = '''
class RepoScope:
    def scan(self):
        pass

def get_repo() -> RepoScope:
    pass

def run():
    r = get_repo()
    r.scan()
'''
    files = [extract_source(src, "app/ret.py")]
    _, rows = resolve_all(files)
    r = {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}
    res = r[("app.ret.run", "r.scan")]
    assert res.kind == RESOLVED
    assert res.via == "annotation"
    assert res.callee_id == "app.ret.RepoScope.scan"
    assert confidence(res) == MEDIUM




def _resolve_sources(sources: dict[str, str]) -> dict[tuple[str, str], Resolution]:
    files = [extract_source(src, path) for path, src in sources.items()]
    _, rows = resolve_all(files)
    return {(call.caller_id, ".".join(call.chain)): res for _, call, res in rows}


def test_uninformative_annotations_fall_back_to_name_guess() -> None:
    """`Any`, TypeVar, `object` không cho biết kiểu: không được khẳng định lời gọi là thư viện
    ngoài, phải đoán theo tên như khi không có annotation (trước đây bị gán external)."""
    r = _resolve_sources({"app/m.py": '''
from typing import Any, TypeVar
T = TypeVar("T")

class Foo:
    def run(self):
        pass

def a(x: Any):
    x.run()

def b(x: T):
    x.run()

def c(x: object):
    x.run()
'''})
    for caller in ("app.m.a", "app.m.b", "app.m.c"):
        res = r[(caller, "x.run")]
        assert res.kind == RESOLVED, caller
        assert res.via == "name", caller
        assert res.callee_id == "app.m.Foo.run"


def test_unresolvable_repo_annotation_is_not_external() -> None:
    """Annotation import từ repo nhưng không tìm thấy class: không biết, không phải external
    với gốc là chính package của repo."""
    r = _resolve_sources({
        "app/__init__.py": "",
        "app/models.py": "class Foo:\n    def run(self):\n        pass\n",
        "app/use.py": "from app.models import Missing\n\ndef f(x: Missing):\n    x.run()\n",
    })
    res = r[("app.use.f", "x.run")]
    assert res.kind != EXTERNAL
    assert res.via == "name"


def test_module_subscript_is_not_type_alias() -> None:
    """`ITEM = CONFIG["a"]` là lấy phần tử, không phải alias kiểu: không bị gán external."""
    r = _resolve_sources({"app/m.py": '''
class Foo:
    def run(self):
        pass

CONFIG = {"a": Foo()}
ITEM = CONFIG["a"]

def f():
    ITEM.run()
'''})
    res = r[("app.m.f", "ITEM.run")]
    assert res.kind == RESOLVED
    assert res.via == "name"


def test_star_args_annotation_is_not_variable_type() -> None:
    """`*items: Foo` thì `items` là tuple: không resolve `items.run()` qua annotation."""
    r = _resolve_sources({"app/m.py": '''
class Foo:
    def run(self):
        pass

def f(*items: Foo, **named: Foo):
    items.run()
    named.run()
'''})
    assert r[("app.m.f", "items.run")].via != "annotation"
    assert r[("app.m.f", "named.run")].via != "annotation"


def test_union_single_candidate_and_nested_attribute() -> None:
    """Union có một class chứa method: resolved (không phải ambiguous một ứng viên).
    Thuộc tính lồng của union: không biết kiểu, không lấy tên field làm tên method."""
    r = _resolve_sources({"app/m.py": '''
class Helper:
    def go(self):
        pass

class X:
    helper: Helper
    def run(self):
        pass

class Y:
    helper: Helper

def f(obj: X | Y):
    obj.run()
    obj.helper.go()
'''})
    res = r[("app.m.f", "obj.run")]
    assert res.kind == RESOLVED
    assert res.callee_id == "app.m.X.run"
    assert confidence(res) == MEDIUM
    nested = r[("app.m.f", "obj.helper.go")]
    assert nested.callee_id != "app.m.X.helper"
    assert nested.via != "annotation"


def test_reexport_through_star_import() -> None:
    """`from pkg import name` khi `pkg/__init__` có `from .helpers import *` và `helpers`
    định nghĩa `name`: lấy thuộc tính (hàm), không phải submodule."""
    r = _resolve_sources({
        "app/__init__.py": "",
        "app/pkg/__init__.py": "from .helpers import *\n",
        "app/pkg/helpers.py": "def work():\n    pass\n",
        "app/pkg/work.py": "def other():\n    pass\n",
        "app/use.py": "from app.pkg import work\n\ndef f():\n    work()\n",
    })
    res = r[("app.use.f", "work")]
    assert res.kind == RESOLVED
    assert res.callee_id == "app.pkg.helpers.work"
