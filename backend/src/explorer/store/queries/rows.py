"""Kiểu dữ liệu trả về của các truy vấn đọc (không phụ thuộc ORM)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import Text, any_, literal
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from ...analysis.entry_points import entry_decorator_for
from ...analysis.resolve.confidence import LEVELS
from ...analysis.test_detection import TEST_LIMITATIONS, is_test_case, is_test_file
from ..models import Edge, Node, Ref

MAX_DEPTH = 10


def in_ids(column: ColumnElement[str] | InstrumentedAttribute[str],
           ids: Iterable[str]) -> ColumnElement[bool]:
    """`column IN (ids)` dưới dạng `column = ANY(:ids)` với MỘT tham số mảng. `.in_(list)` sinh
    mỗi phần tử một bind parameter, nên danh sách quá ~32.000 id (đồ thị lớn) làm PostgreSQL
    từ chối câu lệnh (giới hạn 65.535 tham số)."""
    return column == any_(literal(list(ids), ARRAY(Text)))

__all__ = [
    "MAX_DEPTH",
    "TEST_LIMITATIONS",
    "EdgeInfo",
    "NodeInfo",
    "RefInfo",
    "allowed_confidence",
    "check_depth",
    "in_ids",
    "is_test_case",
    "is_test_file",
]

@dataclass(frozen=True, slots=True)
class NodeInfo:
    id: str
    kind: str
    name: str
    path: str
    parent_id: str | None
    qualname: str | None
    line: int | None
    end_line: int | None
    has_error: bool
    has_children: bool | None = None  # chỉ truy vấn cây mới điền
    decorators: list[str] = field(default_factory=list)
    # Decorator có thể đăng ký hàm cho framework gọi (`mcp.tool`, `app.get`...): lời gọi từ
    # framework không có trong đồ thị, nên "0 nơi gọi" không có nghĩa là không dùng.
    entry_decorator: str | None = None
    is_test: bool = False  # tính lúc quét, xem explorer.analysis.test_detection

    @classmethod
    def of(cls, n: Node, has_children: bool | None = None) -> NodeInfo:
        decorators = list(n.decorators or [])
        return cls(n.id, n.kind, n.name, n.path, n.parent_id, n.qualname, n.line, n.end_line,
                   n.has_error, has_children, decorators,
                   entry_decorator_for(n.path, decorators, n.name),
                   bool(n.is_test))


@dataclass(frozen=True, slots=True)
class EdgeInfo:
    source: str
    target: str
    kind: str
    confidence: str | None
    lines: list[int] = field(default_factory=list)

    @classmethod
    def of(cls, e: Edge) -> EdgeInfo:
        return cls(e.source_id, e.target_id, e.kind, e.confidence, list(e.lines or []))


@dataclass(frozen=True, slots=True)
class RefInfo:
    source: str
    line: int
    name: str
    via: str
    candidates: list[str]

    @classmethod
    def of(cls, r: Ref) -> RefInfo:
        return cls(r.source_id, r.line, r.name, r.via, list(r.candidates))


def allowed_confidence(min_confidence: str) -> list[str]:
    """Các mức tin cậy từ `min_confidence` trở lên, ví dụ "medium" -> ["high", "medium"]."""
    if min_confidence not in LEVELS:
        raise ValueError(f"mức tin cậy không hợp lệ: {min_confidence}")
    return list(LEVELS[: LEVELS.index(min_confidence) + 1])


def check_depth(depth: int) -> int:
    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth phải trong khoảng 1..{MAX_DEPTH}")
    return depth
