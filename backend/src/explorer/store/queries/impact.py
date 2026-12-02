"""Impact: sửa một node thì những node nào có thể bị ảnh hưởng.

Đi ngược cạnh gọi (CALLS, và với MCP: DISPATCHES rồi MCP_CALLS) từ node và mọi node nằm
trong nó (sửa một file hay class ảnh hưởng tới ai gọi các hàm bên trong). Chỉ là ước lượng
tĩnh: thiếu lời gọi động và lời gọi ambiguous không vẽ thành cạnh. Các lời gọi ambiguous
có thể gọi tới vùng bị sửa được trả về riêng trong `possible_refs`.

Kèm hai số đếm trên vùng ảnh hưởng: số bài test và số điểm vào theo decorator. Ý tưởng báo
test liên quan cùng impact lấy từ `graphify_impact(include_risk=true)` của Graphify (xem
docs/reference-graphify.md); ở đây chỉ báo số đếm, không chấm điểm rủi ro.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select

from ...analysis.graph import CALL_KINDS, OVERRIDES
from ...analysis.resolve.confidence import MEDIUM
from ...tenancy import RepoScope
from ..models import Node, Ref
from ._walk import CALLERS, descendants, walk
from .rows import NodeInfo, RefInfo, allowed_confidence, check_depth, in_ids
from .tree import get_node

DEFAULT_DEPTH = 5


@dataclass(frozen=True, slots=True)
class ImpactItem:
    node: NodeInfo
    distance: int  # số bước gọi tới vùng bị sửa


@dataclass(frozen=True, slots=True)
class Impact:
    root: NodeInfo
    changed: list[str]  # root và các node nằm trong nó
    affected: list[ImpactItem]  # sắp theo khoảng cách rồi id, không gồm `changed`
    possible_refs: list[RefInfo]  # lời gọi ambiguous có một ứng viên nằm trong `changed`
    depth: int
    min_confidence: str
    # Hai số đếm trên toàn bộ `affected`. Không quy thành điểm rủi ro: ngưỡng nào là "rủi ro
    # cao" tùy repo, nên chỉ báo số liệu.
    affected_tests_total: int  # số bài test (is_test) bị ảnh hưởng; bằng tests_for().total
    # Số node có decorator điểm vào, theo tên decorator: {"router.get": 3, "mcp.tool": 1}.
    affected_entries: dict[str, int]


def impact(scope: RepoScope, node_id: str, depth: int = DEFAULT_DEPTH,
           min_confidence: str = MEDIUM, follow_overrides: bool = True) -> Impact:
    """`follow_overrides`: sửa method ghi đè (`RepoImpl.save`) thì nơi gọi method được ghi đè
    (`Repo.save`) cũng bị ảnh hưởng, vì lời gọi qua interface có thể chạy tới nó. Method được
    ghi đè có trong `affected`, mỗi bước qua cạnh OVERRIDES tính là một bước."""
    root = get_node(scope, node_id)
    check_depth(depth)
    confidence = allowed_confidence(min_confidence)
    changed = descendants(scope, node_id)
    distances = walk(scope, changed, CALLERS, list(CALL_KINDS), confidence, depth,
                     [OVERRIDES] if follow_overrides else None)
    changed_set = set(changed)
    affected_ids = [i for i in distances if i not in changed_set]

    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    # Quét lại có thể ghi đồ thị mới giữa hai truy vấn: id có trong cạnh nhưng không còn trong
    # bảng node thì bỏ qua (`if i in nodes`) thay vì làm cả request lỗi 500.
    nodes = {n.id: n for n in s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, in_ids(Node.id, affected_ids)))}
    affected = sorted((ImpactItem(NodeInfo.of(nodes[i]), distances[i]) for i in affected_ids if i in nodes),
                      key=lambda item: (item.distance, item.node.id))
    refs = s.scalars(select(Ref).where(Ref.tenant_id == t, Ref.repo_id == r,
                                       Ref.candidates.overlap(changed))
                     .order_by(Ref.source_id, Ref.line, Ref.id))
    entries = Counter(item.node.entry_decorator for item in affected
                      if item.node.entry_decorator is not None)
    return Impact(root, sorted(changed), affected, [RefInfo.of(f) for f in refs], depth,
                  min_confidence, sum(1 for item in affected if item.node.is_test),
                  dict(sorted(entries.items())))
