"""Kết quả trích xuất của một file: định nghĩa (class, hàm, method), lời gọi, import.

Chỉ giữ tên, số dòng và đường dẫn tương đối, không giữ nội dung code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from ...kinds import CLASS, FUNCTION, METHOD
from .calls_imports import Assigned, Call, Reference
from .mcp import McpHandler

__all__ = ["CLASS", "FUNCTION", "METHOD", "Definition", "FileResult", "count_lines",
           "entry_decorator", "module_id_for"]


@dataclass(slots=True)
class Definition:
    id: str  # tên đầy đủ theo module, ví dụ "pkg.mod.Foo.bar"
    name: str
    kind: str  # CLASS | FUNCTION | METHOD
    parent_id: str  # id của phạm vi chứa (module, class hoặc hàm)
    module_id: str
    line: int
    end_line: int
    first_param: str | None = None  # thường là self/cls với method
    bases: list[tuple[str, ...]] = field(default_factory=list)  # chỉ với class
    # Tên decorator theo thứ tự trong code, không kèm đối số: "mcp.tool", "staticmethod".
    decorators: list[str] = field(default_factory=list)
    # Hàm đăng ký với server MCP (`@mcp.tool()`, `@mcp.resource("uri")`...): loại và khóa.
    mcp_handler: McpHandler | None = None
    return_type: tuple[str, ...] | None = None
    # Tên tham số theo thứ tự (gồm self/cls), chỉ với hàm và method. Dùng để nối test với
    # fixture của pytest, vốn được yêu cầu qua tên tham số.
    params: list[str] = field(default_factory=list)


@dataclass(slots=True)
class FileResult:
    rel_path: str  # đường dẫn tương đối, dạng posix
    module_id: str
    is_package: bool
    has_error: bool
    lines: int
    definitions: list[Definition] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    # tên cục bộ -> tên đầy đủ tuyệt đối, ví dụ {"np": "numpy", "Flask": "flask.app.Flask"}
    imports: dict[str, str] = field(default_factory=dict)
    star_imports: list[str] = field(default_factory=list)
    # Import đặt trong thân hàm: id hàm -> {tên: tên đầy đủ}. Chỉ nhìn thấy trong hàm đó và hàm
    # lồng bên trong, không che import cùng tên ở cấp file.
    scoped_imports: dict[str, dict[str, str]] = field(default_factory=dict)
    # Module của `import a.b.c` (không `as`), chỉ dùng cho cạnh IMPORTS; tên gắn vẫn là `a`.
    imported_modules: list[str] = field(default_factory=list)
    # tên tham số và biến cục bộ theo id hàm, dùng khi resolve
    function_locals: dict[str, frozenset[str]] = field(default_factory=dict)
    # Phép gán đơn giản theo id phạm vi: `x = a.b` (bí danh) hoặc `x = f(...)` (kết quả lời gọi).
    # Dùng để đoán kiểu của receiver; phép gán sau cùng trong phạm vi được giữ.
    assignments: dict[str, dict[str, Assigned]] = field(default_factory=dict)
    # Type annotations theo id phạm vi: scope_id -> {tên: tuple_chuỗi_kiểu}
    annotations: dict[str, dict[str, tuple[str, ...]]] = field(default_factory=dict)


# Decorator chỉ bọc hoặc đánh dấu hàm, không đăng ký nó cho framework gọi. So theo phần cuối
# của tên (`functools.lru_cache` -> `lru_cache`, `name.setter` -> `setter`).
_WRAPPER_DECORATORS = frozenset({
    "staticmethod", "classmethod", "property", "cached_property", "setter", "getter",
    "deleter", "abstractmethod", "wraps", "lru_cache", "cache", "contextmanager",
    "asynccontextmanager", "dataclass", "overload", "override", "final", "total_ordering",
    "singledispatch", "singledispatchmethod", "deprecated",
})
# So cả tên: `@patch` là unittest.mock (chèn mock vào test), còn `@router.patch` là route.
_WRAPPER_FULL_NAMES = frozenset(
    f"{prefix}{name}" for prefix in ("", "mock.", "unittest.mock.")
    for name in ("patch", "patch.object", "patch.dict", "patch.multiple"))


def entry_decorator(decorators: list[str]) -> str | None:
    """Decorator đầu tiên có thể đăng ký hàm cho framework gọi (`mcp.tool`, `app.get`,
    `pytest.fixture`...), None nếu chỉ có decorator bọc hàm.

    Chỉ là gợi ý: không biết decorator tự viết làm gì, nên giao diện nói "có thể".
    """
    for name in decorators:
        if (name.rsplit(".", 1)[-1] in _WRAPPER_DECORATORS or name in _WRAPPER_FULL_NAMES
                or name.startswith("pytest.mark.")):
            continue
        return name
    return None


def module_id_for(rel_path: str) -> tuple[str, bool]:
    """Đổi đường dẫn tương đối thành tên module có chấm. Trả về (module_id, is_package)."""
    parts = list(PurePosixPath(rel_path).with_suffix("").parts)
    is_package = bool(parts) and parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return (".".join(parts) or "<root>"), is_package


def count_lines(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)
