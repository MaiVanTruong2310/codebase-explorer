"""Port từ spike/week1-treesitter/tests/test_extract.py (bỏ phần bộ đếm và call_text)."""

from explorer.analysis.parsing.python import (
    CALL_ATTR,
    CALL_DYNAMIC,
    CALL_EXPR,
    CALL_NAME,
    CALL_SUPER,
    entry_decorator,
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


def test_decorators_and_start_line() -> None:
    src = '''@mcp.tool()
def get_weather(city):
    pass

@dataclass
@functools.lru_cache(maxsize=1)
class Conf:
    @property
    def name(self):
        pass

    @name.setter
    def name(self, v):
        pass

@handlers[0]
def odd():
    pass

def plain():
    pass
'''
    defs = {d.id: d for d in extract_source(src, "m.py").definitions}
    assert defs["m.get_weather"].decorators == ["mcp.tool"]
    assert (defs["m.get_weather"].line, defs["m.get_weather"].end_line) == (1, 3)  # từ decorator
    assert defs["m.Conf"].decorators == ["dataclass", "functools.lru_cache"]
    assert defs["m.Conf"].line == 5
    # Extractor giữ cả getter và setter (bỏ trùng làm ở RepoIndex và lúc dựng đồ thị).
    names = [d.decorators for d in extract_source(src, "m.py").definitions if d.name == "name"]
    assert names == [["property"], ["name.setter"]]
    assert defs["m.odd"].decorators == ["handlers[0]"]
    assert (defs["m.plain"].decorators, defs["m.plain"].line) == ([], 20)


def test_entry_decorator() -> None:
    assert entry_decorator(["mcp.tool"]) == "mcp.tool"
    assert entry_decorator(["staticmethod", "app.get"]) == "app.get"
    assert entry_decorator(["router.post", "staticmethod"]) == "router.post"
    assert entry_decorator(["router.patch"]) == "router.patch"  # route PATCH, không phải mock
    for wrappers in (["property"], ["name.setter"], ["functools.lru_cache", "dataclass"],
                     ["pytest.mark.parametrize"], ["patch", "mock.patch.object"], []):
        assert entry_decorator(wrappers) is None, wrappers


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
    # tham số và biến cục bộ dùng khi resolve
    assert fr.function_locals["pkg.sub.mod.top"] == {"x", "y", "args", "z", "kw", "total", "i",
                                                      "inner"}
    assert fr.function_locals["pkg.sub.mod.Foo.method"] == {"self", "n", "result"}


def test_definition_lines() -> None:
    fr = extract_source("class A:\n    def m(self):\n        pass\n\n\ndef f():\n    pass\n")
    lines = {d.name: (d.line, d.end_line) for d in fr.definitions}
    assert lines == {"A": (1, 3), "m": (2, 3), "f": (6, 7)}
    assert fr.lines == 7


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


def test_extract_type_annotations() -> None:
    """R3: Kiểm tra trích xuất type annotations, return_type và module-level aliases."""
    src = '''
from typing import Annotated, Iterator, Optional, TypeAlias
from sqlalchemy.orm import Mapped

ScopeDep = Annotated[RepoScope, Depends(get_scope)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
AliasUnion: TypeAlias = RepoScope | None
ClassUnion: TypeAlias = A | B
FLAGS = READ | WRITE
ITEM = CONFIG["a"]

class Model:
    session: Session
    mapped_id: Mapped[int]
    unsupported_list: list[str]
    unsupported_iter: Iterator[int]

def handler(scope: ScopeDep, timeout: Optional[int] = 5, *args: str, **kw: bytes) -> Result:
    pass

def unannotated_func():
    pass
'''
    fr = extract_source(src, "pkg/mod.py")
    defs = {d.id: d for d in fr.definitions}

    # 1. Return type trên Definition
    assert defs["pkg.mod.handler"].return_type == ("Result",)
    assert defs["pkg.mod.unannotated_func"].return_type is None
    assert defs["pkg.mod.Model"].return_type is None

    # 2. Module-level aliases
    mod_annots = fr.annotations.get("pkg.mod", {})
    assert mod_annots["ScopeDep"] == ("RepoScope",)
    assert mod_annots["SessionDep"] == ("AsyncSession",)
    assert mod_annots["AliasUnion"] == ("RepoScope",)
    assert mod_annots["ClassUnion"] == ("|", "A", "B")
    # Không có annotation: `A | B` và `d["k"]` có thể là dữ liệu, không phải alias kiểu.
    assert "FLAGS" not in mod_annots
    assert "ITEM" not in mod_annots

    # 3. Class fields
    class_annots = fr.annotations.get("pkg.mod.Model", {})
    assert class_annots["session"] == ("Session",)
    assert class_annots["mapped_id"] == ("int",)
    assert class_annots["unsupported_list"] == ("list",)  # vẫn là list, không biết phần tử
    assert "unsupported_iter" not in class_annots

    # 4. Function parameter annotations
    fn_annots = fr.annotations.get("pkg.mod.handler", {})
    assert fn_annots["scope"] == ("ScopeDep",)
    assert fn_annots["timeout"] == ("int",)
    # `*args: str` là tuple, `**kw: bytes` là dict: không ghi kiểu phần tử thành kiểu biến.
    assert "args" not in fn_annots
    assert "kw" not in fn_annots

    # 5. Isolation: annotations KHÔNG bị ghi vào fr.assignments
    assert "ScopeDep" not in fr.assignments.get("pkg.mod", {})
    assert "session" not in fr.assignments.get("pkg.mod.Model", {})
    assert "scope" not in fr.assignments.get("pkg.mod.handler", {})

