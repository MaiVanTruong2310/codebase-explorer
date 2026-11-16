"""Đồ thị quanh một node: ai gọi nó, nó gọi ai, trong `depth` bước."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select

from ...analysis.graph import CALL_KINDS, FILE
from ...analysis.parsing.python import CLASS
from ...analysis.resolve.confidence import LOW
from ...tenancy import RepoScope
from ..models import Edge, Node, Ref
from ._walk import CALLEES, CALLERS, descendants, walk
from .rows import EdgeInfo, NodeInfo, RefInfo, allowed_confidence, check_depth
from .tree import get_node

# Node chứa: lời gọi nằm trong các method/hàm con, không gắn vào chính node này.
CONTAINERS = frozenset({CLASS, FILE})


@dataclass(frozen=True, slots=True)
class Neighborhood:
    center: NodeInfo
    members: list[str]  # center và các node con được tính làm điểm xuất phát
    nodes: list[NodeInfo]  # gồm cả center và members
    edges: list[EdgeInfo]  # mọi cạnh giữa các node trong `nodes`
    refs: list[RefInfo]  # lời gọi ambiguous từ members, không vẽ thành cạnh


def neighborhood(scope: RepoScope, node_id: str, depth: int = 1,
                 kinds: tuple[str, ...] = CALL_KINDS,
                 min_confidence: str = LOW, members: bool = True) -> Neighborhood:
    """Với class và file (khi `members`), xuất phát từ node và mọi node con của nó, vì lời
    gọi được gắn vào method/hàm chứa nó chứ không gắn vào class hay file."""
    center = get_node(scope, node_id)
    check_depth(depth)
    confidence = allowed_confidence(min_confidence)
    start = descendants(scope, node_id) if members and center.kind in CONTAINERS else [node_id]
    ids = set(start)
    ids |= set(walk(scope, start, CALLERS, list(kinds), confidence, depth))
    ids |= set(walk(scope, start, CALLEES, list(kinds), confidence, depth))
    id_list = sorted(ids)

    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    nodes = s.scalars(select(Node).where(Node.tenant_id == t, Node.repo_id == r,
                                         Node.id.in_(id_list)).order_by(Node.id))
    edges = s.scalars(select(Edge).where(
        Edge.tenant_id == t, Edge.repo_id == r, Edge.kind.in_(kinds),
        Edge.source_id.in_(id_list), Edge.target_id.in_(id_list),
        or_(Edge.confidence.is_(None), Edge.confidence.in_(confidence)),
    ).order_by(Edge.kind, Edge.source_id, Edge.target_id))
    refs = s.scalars(select(Ref).where(Ref.tenant_id == t, Ref.repo_id == r,
                                       Ref.source_id.in_(start))
                     .order_by(Ref.source_id, Ref.line, Ref.id))
    return Neighborhood(center, sorted(start), [NodeInfo.of(n) for n in nodes],
                        [EdgeInfo.of(e) for e in edges], [RefInfo.of(f) for f in refs])
