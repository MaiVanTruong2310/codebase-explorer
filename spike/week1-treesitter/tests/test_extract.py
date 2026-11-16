from tsspike.extract import (
    CALL_ATTR,
    CALL_DYNAMIC,
    CALL_EXPR,
    CALL_NAME,
    CALL_SUPER,
    extract_source,
    module_id_for,
    resolve_relative,
)

SOURCE = '''
import os
import os.path as osp
from . import helpers
from ..core.models import Base as B, other
from typing import *

LIMIT = 10
a, (b, c) = 1, (2, 3)

def top(x, y: int = 1, *args, z=2, **kw):
    total = x + y
    for i in range(3):
        total += i
    def inner():
        return total
    return inner()

class Foo(B):
    attr = 1

    def method(self, n):
        result = self.helper(n)
        return result

    @staticmethod
    def helper(n):
        return n

x = top(1)
'''


def test_module_id_for() -> None:
    assert module_id_for("pkg/mod.py") == ("pkg.mod", False)
    assert module_id_for("pkg/__init__.py") == ("pkg", True)
    assert module_id_for("__init__.py") == ("<root>", True)


def test_resolve_relative() -> None:
    assert resolve_relative("pkg.sub.mod", False, 1, "") == "pkg.sub"
    assert resolve_relative("pkg.sub.mod", False, 2, "core") == "pkg.core"
    assert resolve_relative("pkg.sub", True, 1, "x") == "pkg.sub.x"


def test_definitions_and_counts() -> None:
    fr = extract_source(SOURCE, "pkg/sub/mod.py")
    kinds = {d.id: d.kind for d in fr.definitions}
    assert kinds == {
        "pkg.sub.mod.top": "function",
        "pkg.sub.mod.top.inner": "function",
        "pkg.sub.mod.Foo": "class",
        "pkg.sub.mod.Foo.method": "method",
        "pkg.sub.mod.Foo.helper": "method",
    }
    foo = next(d for d in fr.definitions if d.name == "Foo")
    assert foo.bases == [("B",)]
    method = next(d for d in fr.definitions if d.name == "method")
    assert method.first_param == "self"
    assert not fr.has_error
    assert fr.module_variables == 5  # LIMIT, a, b, c, x
    assert fr.import_statements == 5
    # tham số: top(x, y, args, z, kw) + method(self, n) + helper(n) + inner() = 8
    assert fr.parameters == 8
    # biến cục bộ: top -> total, i, inner; method -> result
    assert fr.local_variables == 4


def test_imports_absolute_and_relative() -> None:
    fr = extract_source(SOURCE, "pkg/sub/mod.py")
    assert fr.imports["os"] == "os"
    assert fr.imports["osp"] == "os.path"
    assert fr.imports["helpers"] == "pkg.sub.helpers"
    assert fr.imports["B"] == "pkg.core.models.Base"
    assert fr.imports["other"] == "pkg.core.models.other"
    assert fr.star_imports == ["typing"]


def test_calls_shape_and_caller() -> None:
    src = '''
def f(g):
    g()
    a.b.c()
    super().x()
    items[0].pop()
    get()()
'''
    fr = extract_source(src, "m.py")
    shapes = [(c.kind, c.chain, c.caller_id) for c in fr.calls]
    assert (CALL_NAME, ("g",), "m.f") in shapes
    assert (CALL_ATTR, ("a", "b", "c"), "m.f") in shapes
    assert (CALL_SUPER, ("x",), "m.f") in shapes
    assert (CALL_EXPR, ("pop",), "m.f") in shapes
    assert (CALL_DYNAMIC, (), "m.f") in shapes
    assert (CALL_NAME, ("get",), "m.f") in shapes


def test_parse_error_flag() -> None:
    fr = extract_source("def broken(:\n    pass\n", "bad.py")
    assert fr.has_error


def test_call_text_only_when_requested() -> None:
    assert extract_source("f(1,\n  2)\n").calls[0].text is None
    assert extract_source("f(1,\n  2)\n", keep_call_text=True).calls[0].text == "f(1, 2)"
