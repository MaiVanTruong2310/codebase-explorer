"""Port từ spike/week1-treesitter/tests/test_resolve.py."""

from explorer.analysis.parsing.python import FileResult, extract_source
from explorer.analysis.resolve import (
    AMBIGUOUS,
    EXTERNAL,
    RESOLVED,
    UNRESOLVED,
    Resolution,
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
