"""Tổng quan một repo: số lượng, điểm nóng, vòng import, điểm vào.

Chỉ là số đếm từ đồ thị tĩnh. Không xếp loại "tốt/xấu": fan-in cao có thể là hàm tiện ích
bình thường.

Ý tưởng lấy từ `get_architecture` của codebase-memory-mcp (hotspots, cycles) và `graph_stats`
của Graphify (xem docs/reference-*.md). Phát hiện vòng bằng thuật toán Tarjan tự cài đặt,
không thêm thư viện đồ thị.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from sqlalchemy import func, or_, select

from ...analysis.entry_points import entry_decorator_for
from ...analysis.graph import CALL_KINDS, IMPORTS
from ...analysis.kinds import CLASS, FUNCTION, METHOD
from ...analysis.resolve.confidence import MEDIUM
from ...tenancy import RepoScope
from ..models import Edge, Node
from .dead_code import is_test_support
from .rows import NodeInfo, allowed_confidence, in_ids

DEFAULT_LIMIT = 20
MAX_LIMIT = 200


@dataclass(frozen=True, slots=True)
class Hotspot:
    node: NodeInfo
    fan_in: int  # số node khác nhau gọi tới node này
    fan_out: int  # số node khác nhau mà node này gọi tới


@dataclass(frozen=True, slots=True)
class Architecture:
    node_counts: dict[str, int]  # theo loại node
    edge_counts: dict[str, int]  # theo loại cạnh, mọi mức tin cậy
    tests_total: int  # số bài test (is_test)
    entries: dict[str, int]  # số hàm điểm vào theo tên decorator
    hotspots: list[Hotspot]  # fan-in lớn nhất trước, tối đa `limit`; không gồm code hỗ trợ test
    # Mỗi vòng là các file import lẫn nhau, tối đa `limit`. Tính mọi câu import, kể cả
    # import đặt trong hàm để tránh vòng lúc nạp module, nên vòng ở đây là phụ thuộc lẫn
    # nhau về mặt thiết kế, chưa chắc gây lỗi import khi chạy.
    import_cycles: list[list[str]]
    import_cycles_total: int
    min_confidence: str


def _is_test_support(path: str) -> bool:
    """File test hoặc hỗ trợ test: quy ước của `dead_code` (pytest, `conftest.py`, file test
    TS/JS, thư mục `tests`/`test`/`__tests__`/`e2e`, project C# `*.Tests`) và Java (mọi file
    dưới `src/test/` theo quy ước Maven/Gradle)."""
    if path.endswith(".java") and (path.startswith("src/test/") or "/src/test/" in path):
        return True
    return is_test_support(path)


# Số node đọc mỗi lượt khi chọn điểm nóng: đọc dần theo thứ tự fan-in và dừng khi đủ `limit`,
# không nạp mọi node được gọi của repo vào RAM.
_HOTSPOT_BATCH = 500


def strongly_connected(graph: dict[str, list[str]]) -> list[list[str]]:
    """Các thành phần liên thông mạnh có từ hai đỉnh trở lên (Tarjan, không đệ quy để không
    vượt giới hạn đệ quy của Python với chuỗi import dài). Mỗi thành phần đã sắp xếp."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    result: list[list[str]] = []
    for root in sorted(graph):
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = len(index)
                stack.append(v)
                on_stack.add(v)
            neighbors = graph.get(v, [])
            if i < len(neighbors):
                work.append((v, i + 1))
                w = neighbors[i]
                if w not in index:
                    work.append((w, 0))
                elif w in on_stack:
                    low[v] = min(low[v], index[w])
                continue
            if low[v] == index[v]:
                component: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    component.append(w)
                    if w == v:
                        break
                if len(component) > 1:
                    result.append(sorted(component))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
    return sorted(result)


def architecture(scope: RepoScope, min_confidence: str = MEDIUM,
                 limit: int = DEFAULT_LIMIT) -> Architecture:
    """`min_confidence` chỉ áp dụng cho fan-in và fan-out của điểm nóng."""
    confidence = allowed_confidence(min_confidence)
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit phải trong khoảng 1..{MAX_LIMIT}")
    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    mine_n = (Node.tenant_id == t, Node.repo_id == r)
    mine_e = (Edge.tenant_id == t, Edge.repo_id == r)

    node_counts = {kind: n for kind, n in s.execute(
        select(Node.kind, func.count()).where(*mine_n).group_by(Node.kind))}
    edge_counts = {kind: n for kind, n in s.execute(
        select(Edge.kind, func.count()).where(*mine_e).group_by(Edge.kind))}

    tests_total = 0
    entries: Counter[str] = Counter()
    for is_test, decorators, path, name in s.execute(
            select(Node.is_test, Node.decorators, Node.path, Node.name)
            .where(*mine_n, Node.kind.in_((FUNCTION, METHOD)))):
        tests_total += bool(is_test)
        entry = entry_decorator_for(path, list(decorators or []), name)
        if entry is not None:
            entries[entry] += 1

    calls = (*mine_e, Edge.kind.in_(CALL_KINDS), Edge.source_id != Edge.target_id,
             or_(Edge.confidence.is_(None), Edge.confidence.in_(confidence)))
    fan_in = {i: n for i, n in s.execute(
        select(Edge.target_id, func.count(Edge.source_id.distinct())).where(*calls)
        .group_by(Edge.target_id))}
    fan_out = {i: n for i, n in s.execute(
        select(Edge.source_id, func.count(Edge.target_id.distinct())).where(*calls)
        .group_by(Edge.source_id))}
    top = sorted(fan_in, key=lambda i: (-fan_in[i], i))
    # Bỏ code hỗ trợ test (fixture, hàm trong file test): fan-in của chúng chỉ nói test dùng
    # chung fixture. Fan-in của code sản phẩm vẫn tính cả lời gọi từ test.
    hotspots: list[Hotspot] = []
    for start in range(0, len(top), _HOTSPOT_BATCH):
        batch = top[start:start + _HOTSPOT_BATCH]
        nodes = {n.id: n for n in s.scalars(select(Node).where(
            *mine_n, in_ids(Node.id, batch), Node.kind.in_((FUNCTION, METHOD, CLASS))))}
        hotspots.extend(Hotspot(NodeInfo.of(nodes[i]), fan_in[i], fan_out.get(i, 0))
                        for i in batch if i in nodes and not _is_test_support(nodes[i].path))
        if len(hotspots) >= limit:
            break
    hotspots = hotspots[:limit]

    imports: dict[str, list[str]] = {}
    for source, target in s.execute(
            select(Edge.source_id, Edge.target_id).where(*mine_e, Edge.kind == IMPORTS)
            .order_by(Edge.source_id, Edge.target_id)):
        imports.setdefault(source, []).append(target)
    cycles = strongly_connected(imports)

    return Architecture(dict(sorted(node_counts.items())), dict(sorted(edge_counts.items())),
                        tests_total, dict(sorted(entries.items())), hotspots, cycles[:limit],
                        len(cycles), min_confidence)
