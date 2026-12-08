"""Đường gọi ngắn nhất từ node nguồn tới node đích.

Với file và class, điểm đầu và điểm cuối là node đó và mọi node nằm trong nó, vì cạnh gọi
gắn vào hàm/method chứ không gắn vào file hay class.

Không liệt kê đường đi trong SQL (số đường có thể bùng nổ ở đồ thị dày). Thay vào đó:

1. `d_src[v]`: khoảng cách xuôi từ tập nguồn tới v; `d_tgt[v]`: khoảng cách từ v tới tập đích
   (hai lần `walk`, mỗi lần tối đa số node nhân độ sâu).
2. L = khoảng cách nhỏ nhất tới một node đích.
3. Giữ cạnh (u, v) có `d_src[v] == d_src[u] + 1` và `d_tgt[u] == d_tgt[v] + 1`. Đồ thị con
   này không có chu trình, không có ngõ cụt, và mọi đường từ nguồn tới đích trong nó dài
   đúng L, nên duyệt theo chiều sâu dừng được ngay khi đủ `k_paths` đường.

Chỉ là đường tĩnh trong đồ thị: không chứng minh code chạy qua đường đó.

Ý tưởng truy vấn lấy từ `trace_path` của codebase-memory-mcp và `graphify_trace` của Graphify
(xem docs/reference-*.md); thuật toán và cài đặt là của dự án này.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise

from sqlalchemy import or_, select

from ...analysis.graph import CALL_KINDS, DIRECTORY, OVERRIDES
from ...analysis.resolve.confidence import MEDIUM
from ...core.errors import InvalidQueryError
from ...tenancy import RepoScope
from ..models import Edge, Node
from ._snapshot import repeatable_read
from ._walk import CALLEES, CALLERS, descendants, walk
from .rows import EdgeInfo, NodeInfo, allowed_confidence, check_depth, in_ids
from .tree import get_node

DEFAULT_DEPTH = 5
DEFAULT_PATHS = 5
MAX_PATHS = 20


@dataclass(frozen=True, slots=True)
class Trace:
    source: NodeInfo
    target: NodeInfo
    distance: int | None  # số bước gọi của đường ngắn nhất; None nếu không có trong `depth`
    paths: list[list[str]]  # tối đa `k_paths` đường, mỗi đường là danh sách id node
    nodes: list[NodeInfo]  # node trên các đường trả về
    edges: list[EdgeInfo]  # cạnh trên các đường trả về
    truncated: bool  # còn đường ngắn nhất khác chưa trả về
    depth: int
    min_confidence: str


def _paths(starts: list[str], ends: set[str], nxt: dict[str, list[str]]) -> Iterator[list[str]]:
    """Mọi đường từ `starts` tới `ends` trong đồ thị con, theo thứ tự từ điển."""
    stack: list[list[str]] = [[s] for s in reversed(starts)]
    while stack:
        path = stack.pop()
        if path[-1] in ends:
            yield path
            continue
        for following in reversed(nxt.get(path[-1], [])):
            stack.append([*path, following])


def trace(scope: RepoScope, source_id: str, target_id: str, depth: int = DEFAULT_DEPTH,
          min_confidence: str = MEDIUM, k_paths: int = DEFAULT_PATHS,
          follow_overrides: bool = True) -> Trace:
    """`follow_overrides`: đường gọi được đi từ method của interface hoặc lớp cha sang method
    ghi đè nó (ngược chiều cạnh OVERRIDES), vì lời gọi qua interface có thể chạy tới đó. Bước
    như vậy trả về cạnh OVERRIDES gốc (chiều method ghi đè -> method được ghi đè)."""
    source, target = get_node(scope, source_id), get_node(scope, target_id)
    check_depth(depth)
    if not 1 <= k_paths <= MAX_PATHS:
        raise ValueError(f"k_paths phải trong khoảng 1..{MAX_PATHS}")
    confidence = allowed_confidence(min_confidence)
    if DIRECTORY in (source.kind, target.kind):
        raise InvalidQueryError("thư mục không có cạnh: chọn file, class hoặc hàm")
    start_ids = set(descendants(scope, source_id))
    end_ids = set(descendants(scope, target_id))
    if start_ids & end_ids:
        raise InvalidQueryError("node nguồn và đích trùng nhau hoặc chứa nhau")

    kinds = list(CALL_KINDS)
    reverse = [OVERRIDES] if follow_overrides else []
    d_src = walk(scope, sorted(start_ids), CALLEES, kinds, confidence, depth, reverse)
    reached = [d_src[i] for i in end_ids if i in d_src]
    if not reached:
        return Trace(source, target, None, [], [], [], False, depth, min_confidence)
    length = min(reached)
    d_tgt = walk(scope, sorted(end_ids), CALLERS, kinds, confidence, depth, reverse)
    on_path = sorted(v for v, d in d_src.items() if v in d_tgt and d + d_tgt[v] == length)

    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    repeatable_read(s)  # một ảnh chụp cho mọi câu SELECT bên dưới
    candidates = s.scalars(select(Edge).where(
        Edge.tenant_id == t, Edge.repo_id == r, Edge.kind.in_(kinds + reverse),
        in_ids(Edge.source_id, on_path), in_ids(Edge.target_id, on_path),
        or_(Edge.confidence.is_(None), Edge.confidence.in_(confidence)),
    ).order_by(Edge.source_id, Edge.target_id, Edge.kind))

    def step(e: Edge) -> tuple[str, str]:
        """Chiều đi của cạnh trên đường gọi: cạnh OVERRIDES đi ngược."""
        return (e.target_id, e.source_id) if e.kind in reverse else (e.source_id, e.target_id)

    forward = [e for e in candidates
               if d_src[step(e)[1]] == d_src[step(e)[0]] + 1
               and d_tgt[step(e)[0]] == d_tgt[step(e)[1]] + 1]
    nxt: dict[str, list[str]] = {}
    for e in forward:
        u, v = step(e)
        if v not in nxt.setdefault(u, []):
            nxt[u].append(v)

    starts = [v for v in on_path if d_src[v] == 0]
    ends = {v for v in on_path if d_tgt[v] == 0}
    found: list[list[str]] = []
    truncated = False
    for path in _paths(starts, ends, nxt):
        if len(found) == k_paths:
            truncated = True
            break
        found.append(path)

    steps = {(a, b) for path in found for a, b in pairwise(path)}
    used = sorted({v for path in found for v in path})
    nodes = s.scalars(select(Node).where(Node.tenant_id == t, Node.repo_id == r,
                                         in_ids(Node.id, used)).order_by(Node.id))
    return Trace(source, target, length, found, [NodeInfo.of(n) for n in nodes],
                 [EdgeInfo.of(e) for e in forward if step(e) in steps],
                 truncated, depth, min_confidence)
