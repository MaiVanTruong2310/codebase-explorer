"""Từ các dòng đã sửa tới node bị sửa, vùng ảnh hưởng và bài test liên quan.

Đầu vào là danh sách (file, các khoảng dòng) do người gọi cung cấp, ví dụ lấy từ
`git diff --unified=0`. Truy vấn không tự chạy git và không đọc mã nguồn: chỉ so số dòng với
vị trí node trong đồ thị. Vì vậy **số dòng phải khớp với phiên bản đã quét** (xem
`commit_sha` của repo); sửa xong chưa quét lại thì số dòng của các node phía dưới chỗ sửa có
thể đã lệch.

Ý tưởng lấy từ `detect_changes` của codebase-memory-mcp (ánh xạ diff sang symbol bị ảnh
hưởng và test; xem docs/reference-codebase-memory-mcp.md). Ở đây không phân loại rủi ro.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select

from ...analysis.graph import CALL_KINDS, FILE, OVERRIDES
from ...analysis.kinds import CLASS, FUNCTION, METHOD
from ...analysis.resolve.confidence import MEDIUM
from ...core.errors import InvalidQueryError
from ...tenancy import RepoScope
from ..models import Node
from ._walk import CALLERS, descendants, walk
from .impact import DEFAULT_DEPTH, ImpactItem
from .rows import NodeInfo, allowed_confidence, check_depth

MAX_FILES = 500
MAX_RANGES = 5000


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str  # đường dẫn tương đối dạng posix, là id của node file
    lines: Sequence[tuple[int, int]] = ()  # các khoảng [đầu, cuối]; rỗng nghĩa là cả file


@dataclass(frozen=True, slots=True)
class Changes:
    # Node trong cùng nhất chứa dòng bị sửa (method, không kèm class chứa nó). Dòng nằm ngoài
    # mọi class và hàm thuộc về node file.
    changed: list[NodeInfo]
    # File không có trong đồ thị (file mới, ngôn ngữ chưa hỗ trợ, bị bỏ qua).
    unknown_files: list[str]
    affected: list[ImpactItem]  # node gọi tới vùng bị sửa, gần nhất trước
    affected_tests: list[ImpactItem]  # phần của `affected` là bài test
    changed_tests: list[NodeInfo]  # bài test nằm ngay trong vùng bị sửa
    affected_entries: dict[str, int]
    depth: int
    min_confidence: str


def _overlaps(node: Node, ranges: Sequence[tuple[int, int]]) -> bool:
    if node.line is None or node.end_line is None:
        return False
    return any(start <= node.end_line and end >= node.line for start, end in ranges)


def _has_gap(start: int, end: int, nodes: list[Node]) -> bool:
    """Khoảng [start, end] có dòng nào không nằm trong node nào của `nodes` không."""
    spans = sorted((n.line, n.end_line) for n in nodes
                   if n.line is not None and n.end_line is not None)
    current = start
    for first, last in spans:
        if first > current:
            break
        current = max(current, last + 1)
        if current > end:
            return False
    return current <= end


def changes(scope: RepoScope, files: Sequence[FileChange], depth: int = DEFAULT_DEPTH,
            min_confidence: str = MEDIUM, follow_overrides: bool = True) -> Changes:
    """`follow_overrides`: như `impact`, sửa method ghi đè thì nơi gọi method được ghi đè
    (interface, lớp cha) cũng bị ảnh hưởng."""
    check_depth(depth)
    confidence = allowed_confidence(min_confidence)
    if len(files) > MAX_FILES or sum(len(f.lines) for f in files) > MAX_RANGES:
        raise InvalidQueryError(f"tối đa {MAX_FILES} file và {MAX_RANGES} khoảng dòng")
    for f in files:
        if any(start < 1 or end < start for start, end in f.lines):
            raise InvalidQueryError("khoảng dòng phải có 1 <= đầu <= cuối")
    s, t, r = scope.session, scope.tenant_id, scope.repo_id

    changed: dict[str, Node] = {}
    start_ids: set[str] = set()
    unknown: list[str] = []
    for f in files:
        file_node = s.scalar(select(Node).where(
            Node.tenant_id == t, Node.repo_id == r, Node.id == f.path, Node.kind == FILE))
        if file_node is None:
            unknown.append(f.path)
            continue
        if not f.lines:
            changed[file_node.id] = file_node
            start_ids.update(descendants(scope, file_node.id))
            continue
        defs = list(s.scalars(select(Node).where(
            Node.tenant_id == t, Node.repo_id == r, Node.path == f.path,
            Node.kind.in_((CLASS, FUNCTION, METHOD)))))
        hit = [n for n in defs if _overlaps(n, f.lines)]
        parents = {n.parent_id for n in hit}
        for n in hit:
            if n.id not in parents:  # node trong cùng: không có node con nào cũng bị sửa
                changed[n.id] = n
                start_ids.update(descendants(scope, n.id))
        # Dòng nằm ngoài mọi class và hàm: code cấp module, gắn vào node file.
        top_level = [n for n in defs if n.parent_id == f.path]
        if any(_has_gap(start, end, top_level) for start, end in f.lines):
            changed[file_node.id] = file_node
            start_ids.add(file_node.id)

    distances = walk(scope, sorted(start_ids), CALLERS, list(CALL_KINDS), confidence, depth,
                     [OVERRIDES] if follow_overrides else None)
    affected_ids = [i for i in distances if i not in start_ids]
    # Quét lại có thể ghi đồ thị mới giữa hai truy vấn: id có trong cạnh nhưng không còn trong
    # bảng node thì bỏ qua (`if i in nodes`) thay vì làm cả request lỗi 500.
    nodes = {n.id: n for n in s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, Node.id.in_(affected_ids)))}
    affected = sorted((ImpactItem(NodeInfo.of(nodes[i]), distances[i]) for i in affected_ids if i in nodes),
                      key=lambda item: (item.distance, item.node.id))
    inside = [NodeInfo.of(n) for n in s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, Node.id.in_(sorted(start_ids)))
        .order_by(Node.id))]
    entries = Counter(i.node.entry_decorator for i in affected
                      if i.node.entry_decorator is not None)
    return Changes(
        changed=sorted((NodeInfo.of(n) for n in changed.values()), key=lambda n: n.id),
        unknown_files=sorted(unknown), affected=affected,
        affected_tests=[i for i in affected if i.node.is_test],
        changed_tests=[n for n in inside if n.is_test],
        affected_entries=dict(sorted(entries.items())), depth=depth,
        min_confidence=min_confidence)
