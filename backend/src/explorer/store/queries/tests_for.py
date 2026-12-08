"""Bài test nào đi tới một node qua cạnh gọi.

Đi ngược cạnh gọi từ node và mọi node nằm trong nó (giống impact), rồi giữ lại các node là
bài test (`is_test_case`). Chỉ là liên kết tĩnh trong đồ thị, không phải độ phủ khi chạy:
xem TEST_LIMITATIONS.

Ý tưởng lấy từ `graphify_tests_for` của Graphify và cạnh TESTS của codebase-memory-mcp (xem
docs/reference-*.md); ở đây không lưu cạnh riêng mà tính từ cạnh gọi đã có.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from ...analysis.graph import CALL_KINDS, OVERRIDES
from ...analysis.kinds import FUNCTION, METHOD
from ...analysis.resolve.confidence import MEDIUM, rank
from ...tenancy import RepoScope
from ..models import Node
from ._snapshot import repeatable_read
from ._walk import CALLERS, descendants, walk
from .rows import TEST_LIMITATIONS, NodeInfo, allowed_confidence, check_depth, in_ids
from .tree import get_node

DEFAULT_DEPTH = 5


@dataclass(frozen=True, slots=True)
class TestItem:
    __test__ = False  # không phải class test của pytest

    node: NodeInfo
    distance: int  # số bước gọi ngắn nhất tới vùng mục tiêu, ở ngưỡng `confidence`
    # Ngưỡng cao nhất mà test vẫn tới được vùng mục tiêu: "high" nghĩa là có đường chỉ gồm
    # cạnh high; "medium" nghĩa là mọi đường đều cần ít nhất một cạnh medium.
    confidence: str


@dataclass(frozen=True, slots=True)
class TestsFor:
    __test__ = False

    root: NodeInfo
    tests: list[TestItem]  # sắp theo khoảng cách, rồi mức tin cậy giảm dần, rồi id
    depth: int
    min_confidence: str
    limitations: tuple[str, ...]

    @property
    def total(self) -> int:
        return len(self.tests)


def tests_for(scope: RepoScope, node_id: str, depth: int = DEFAULT_DEPTH,
              min_confidence: str = MEDIUM, follow_overrides: bool = True) -> TestsFor:
    """`follow_overrides`: như `impact`, test gọi method của interface được tính là test của
    method ghi đè nó."""
    root = get_node(scope, node_id)
    check_depth(depth)
    levels = allowed_confidence(min_confidence)  # từ cao xuống thấp
    changed = descendants(scope, node_id)
    changed_set = set(changed)

    # Ngưỡng đầu tiên (cao nhất) mà node xuất hiện là mức tin cậy của nó.
    best: dict[str, tuple[int, str]] = {}
    for i, level in enumerate(levels):
        reached = walk(scope, changed, CALLERS, list(CALL_KINDS), levels[: i + 1], depth,
                       [OVERRIDES] if follow_overrides else None)
        for found, distance in reached.items():
            if found not in changed_set and found not in best:
                best[found] = (distance, level)

    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    repeatable_read(s)  # một ảnh chụp cho mọi câu SELECT bên dưới
    nodes = s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, in_ids(Node.id, sorted(best)),
        Node.kind.in_((FUNCTION, METHOD))))
    tests = [TestItem(info, *best[info.id]) for n in nodes
             if (info := NodeInfo.of(n)).is_test]
    tests.sort(key=lambda item: (item.distance, -rank(item.confidence), item.node.id))
    return TestsFor(root, tests, depth, min_confidence, TEST_LIMITATIONS)
