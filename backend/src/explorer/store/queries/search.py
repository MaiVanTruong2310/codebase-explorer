"""Tìm node theo tên trong một repo (ô tìm kiếm của giao diện)."""

from __future__ import annotations

from sqlalchemy import case, func, or_, select

from ...analysis.graph import DIRECTORY
from ...tenancy import RepoScope
from ..models import Node
from .rows import NodeInfo

MAX_RESULTS = 50


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_nodes(scope: RepoScope, text: str, limit: int = 20) -> list[NodeInfo]:
    """Khớp không phân biệt hoa thường với tên, tên trong file hoặc đường dẫn.

    Thứ tự: trùng tên hoàn toàn, tên bắt đầu bằng chuỗi tìm, tên chứa chuỗi tìm, tên
    trong file chứa chuỗi tìm (khớp ở class bao ngoài), rồi chỉ khớp đường dẫn; trong mỗi
    nhóm, class/hàm trước file, tên ngắn trước. Không trả về thư mục.
    """
    text = text.strip()
    if not text:
        return []
    limit = max(1, min(limit, MAX_RESULTS))
    pattern = f"%{_escape_like(text.lower())}%"
    name = func.lower(Node.name)
    qualname = func.lower(func.coalesce(Node.qualname, ""))
    rank = case(
        (name == text.lower(), 0),
        (name.like(f"{_escape_like(text.lower())}%", escape="\\"), 1),
        (name.like(pattern, escape="\\"), 2),
        (qualname.like(pattern, escape="\\"), 3),
        else_=4,
    )
    kind_rank = case((Node.kind == "file", 1), else_=0)
    rows = scope.session.scalars(
        select(Node)
        .where(Node.tenant_id == scope.tenant_id, Node.repo_id == scope.repo_id,
               Node.kind != DIRECTORY,
               or_(name.like(pattern, escape="\\"), qualname.like(pattern, escape="\\"),
                   func.lower(Node.path).like(pattern, escape="\\")))
        .order_by(rank, kind_rank, func.length(Node.name), Node.id.collate("C"))
        .limit(limit))
    return [NodeInfo.of(n) for n in rows]
