from tsspike.extract import FileResult, extract_source
from tsspike.resolve import AMBIGUOUS, EXTERNAL, RESOLVED, UNRESOLVED, Resolution, resolve_all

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
    assert amb.prediction().startswith("ambiguous(2)")


def test_unresolved_reasons() -> None:
    r = _resolve()
    assert r[("scripts.main.main", "callback")].reason == "local_variable"
    assert r[("scripts.main.main", "totally_unknown")].reason == "no_definition"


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
