"""Đồ thị quanh một node: ai gọi nó, nó gọi ai, trong `depth` bước."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select

from ...analysis.graph import CALL_KINDS, FILE
from ...analysis.parsing.python import CLASS
from ...analysis.resolve.confidence import LOW
from ...core.errors import InvalidQueryError
from ...tenancy import RepoScope
from ..models import Edge, Node, Ref
from ._snapshot import repeatable_read
from ._walk import CALLEES, CALLERS, descendants, walk
from .rows import EdgeInfo, NodeInfo, RefInfo, allowed_confidence, check_depth, in_ids
from .tree import get_node

# Node chứa: lời gọi nằm trong các method/hàm con, không gắn vào chính node này.
CONTAINERS = frozenset({CLASS, FILE})

# Trần cho một đồ thị lân cận. Giao diện không vẽ nổi hơn thế, và không có trần thì một node
# trung tâm ở repo lớn kéo cả repo vào một response (payload và RAM không giới hạn).
MAX_NODES = 10_000
MAX_EDGES = 50_000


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
    if len(ids) > MAX_NODES:
        raise InvalidQueryError(
            f"đồ thị quanh node này có hơn {MAX_NODES} node; giảm độ sâu hoặc nâng mức tin cậy")
    id_list = sorted(ids)

    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    repeatable_read(s)  # một ảnh chụp cho mọi câu SELECT bên dưới
    nodes = s.scalars(select(Node).where(Node.tenant_id == t, Node.repo_id == r,
                                         in_ids(Node.id, id_list)).order_by(Node.id))
    edges = list(s.scalars(select(Edge).where(
        Edge.tenant_id == t, Edge.repo_id == r, Edge.kind.in_(kinds),
        in_ids(Edge.source_id, id_list), in_ids(Edge.target_id, id_list),
        or_(Edge.confidence.is_(None), Edge.confidence.in_(confidence)),
    ).order_by(Edge.kind, Edge.source_id, Edge.target_id).limit(MAX_EDGES + 1)))
    if len(edges) > MAX_EDGES:
        raise InvalidQueryError(
            f"đồ thị quanh node này có hơn {MAX_EDGES} cạnh; giảm độ sâu hoặc nâng mức tin cậy")
    refs = s.scalars(select(Ref).where(Ref.tenant_id == t, Ref.repo_id == r,
                                       in_ids(Ref.source_id, start))
                     .order_by(Ref.source_id, Ref.line, Ref.id))
    return Neighborhood(center, sorted(start), [NodeInfo.of(n) for n in nodes],
                        [EdgeInfo.of(e) for e in edges], [RefInfo.of(f) for f in refs])
