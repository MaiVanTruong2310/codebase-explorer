"""So sánh hai đồ thị (hai commit của cùng một repo): hàm nào thêm, sửa, xoá và nơi nào gọi tới
chúng. Thuần bộ nhớ, không đụng DB hay mạng; việc lấy mã nguồn của từng commit nằm ở
`worker/commit_compare.py`.

Ba phần:

- `diff_nodes`: so file, class, hàm, method theo id và hash thân (`fingerprint.py`), cùng cách
  với `worker/scan_changes.py` nhưng giữa hai đồ thị dựng trong cùng một lần chạy, nên không
  vướng việc hai bản quét dùng hai phiên bản pipeline khác nhau.
- `impacted_by`: đi ngược cạnh gọi (và OVERRIDES) từ các node bị đổi, như `store/queries/
  impact.py` nhưng trên đồ thị trong bộ nhớ.
- `nodes_in_ranges` và `parse_unified_diff`: ánh xạ khoảng dòng của một `git diff` sang hàm
  trong đồ thị gốc, để xem trước khi push mà không cần gửi mã nguồn lên server.

Cách chọn node gốc của vùng ảnh hưởng:

- Hàm hoặc method bị sửa: nơi gọi tính trên đồ thị MỚI (những ai đang gọi bản đã sửa).
- Hàm, method hoặc class bị xoá: nơi gọi tính trên đồ thị CŨ, rồi chỉ giữ những node còn tồn
  tại ở bản mới (nơi gọi còn sót lại có thể đã hỏng). Nơi gọi đã bị xoá cùng không đáng kể.
- Class bị sửa mà không method nào của nó bị sửa (đổi thuộc tính, decorator): tính như hàm.
- Node thêm mới không phải node gốc: chưa ai gọi tới nó trước thay đổi này.
- File bị sửa mà không hàm hay class nào bên trong bị sửa (đổi import, hằng số, code cấp
  module): chỉ đếm, không tính vùng ảnh hưởng.

Giới hạn (trả kèm kết quả trong `LIMITATIONS`): ước lượng tĩnh, thiếu lời gọi động; ID node là
đường dẫn cộng tên nên đổi tên hay chuyển hàm hiện thành một xoá và một thêm; sửa comment hay
docstring cũng tính là sửa; chỉ báo số đếm, không chấm điểm rủi ro.

Ý tưởng so đồ thị theo commit lấy từ cách `graphify_impact(include_risk=true)` của Graphify báo
vùng ảnh hưởng cùng bài test liên quan (xem docs/reference-graphify.md); cách tính và dữ liệu
là của dự án này.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field

from .fingerprint import FINGERPRINT_KINDS
from .graph import CALL_KINDS, FILE, OVERRIDES, Graph, Node
from .kinds import CLASS, FUNCTION, METHOD
from .resolve.confidence import MEDIUM, rank

ADDED, MODIFIED, REMOVED = "added", "modified", "removed"
DEFAULT_DEPTH = 5
MAX_DEPTH = 10
# Trần số node ảnh hưởng trả về: một thay đổi ở hàm tiện ích có thể chạm hàng nghìn node.
MAX_IMPACTED = 500
# Trần số node đổi trả về (hàm, class trước, file sau); số đếm vẫn tính trên toàn bộ.
MAX_CHANGED = 2000

LIMITATIONS: tuple[str, ...] = (
    ("Ước lượng tĩnh theo đồ thị lời gọi: thiếu lời gọi động (callback, tham số hàm) và lời "
     "gọi ambiguous."),
    ("ID node là đường dẫn cộng tên: đổi tên hoặc chuyển hàm sang file khác hiện thành một "
     "node xoá và một node thêm."),
    "Sửa comment hoặc docstring cũng tính là sửa.",
    "Node thêm mới chưa có nơi gọi trước thay đổi nên không tạo vùng ảnh hưởng.",
    "Chỉ báo số đếm, không chấm điểm rủi ro.",
)

_DEFS = frozenset({CLASS, FUNCTION, METHOD})
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@")


@dataclass(frozen=True, slots=True)
class ChangedNode:
    node_id: str
    change: str  # added | modified | removed
    kind: str
    name: str
    path: str
    line: int | None


@dataclass(frozen=True, slots=True)
class ImpactedNode:
    node_id: str
    kind: str
    name: str
    path: str
    line: int | None
    distance: int  # số bước gọi tới node bị đổi gần nhất
    is_test: bool


@dataclass(slots=True)
class Comparison:
    changed: list[ChangedNode]
    impacted: list[ImpactedNode]
    # Số đếm theo loại thay đổi, số node ảnh hưởng, số bài test bị ảnh hưởng, số file chỉ đổi
    # ở cấp module (không có hàm hay class nào bên trong bị sửa).
    counts: dict[str, int]
    truncated: bool  # có hơn MAX_IMPACTED node ảnh hưởng; chỉ trả phần gần nhất
    depth: int
    limitations: tuple[str, ...] = field(default=LIMITATIONS)
    changed_truncated: bool = False  # có hơn MAX_CHANGED node đổi; `changed` chỉ là một phần


# ---- so node ------------------------------------------------------------------------------


def diff_nodes(base: Graph, head: Graph) -> list[ChangedNode]:
    """Node thêm, sửa, xoá giữa hai đồ thị, sắp theo id. Chỉ so file, class, hàm, method."""
    old = {n.id: n for n in base.nodes if n.kind in FINGERPRINT_KINDS}
    new = {n.id: n for n in head.nodes if n.kind in FINGERPRINT_KINDS}
    rows: list[ChangedNode] = []
    for node_id, node in new.items():
        before = old.get(node_id)
        if before is None:
            rows.append(_changed(node, ADDED))
        elif before.body_hash and node.body_hash and before.body_hash != node.body_hash:
            rows.append(_changed(node, MODIFIED))
    for node_id, node in old.items():
        if node_id not in new:
            rows.append(_changed(node, REMOVED))
    rows.sort(key=lambda r: r.node_id)
    return rows


def _changed(node: Node, change: str) -> ChangedNode:
    return ChangedNode(node.id, change, node.kind, node.name, node.path, node.line)


# ---- vùng ảnh hưởng -----------------------------------------------------------------------


def _callers_index(graph: Graph, min_confidence: str) -> dict[str, list[str]]:
    """{node: các node gọi tới nó}, gồm cả đi từ method ghi đè lên method được ghi đè."""
    floor = rank(min_confidence)
    callers: dict[str, list[str]] = defaultdict(list)
    for edge in graph.edges:
        if edge.kind in CALL_KINDS:
            if edge.confidence is None or rank(edge.confidence) >= floor:
                callers[edge.target].append(edge.source)
        elif edge.kind == OVERRIDES:
            # Đi ngược lời gọi: từ method ghi đè lên method của interface rồi tới nơi gọi nó.
            callers[edge.source].append(edge.target)
    return callers


def impacted_by(graph: Graph, seeds: list[str], depth: int = DEFAULT_DEPTH,
                min_confidence: str = MEDIUM) -> dict[str, int]:
    """{node: khoảng cách nhỏ nhất tới một node trong `seeds`}, không gồm chính `seeds`."""
    callers = _callers_index(graph, min_confidence)
    seed_set = set(seeds)
    dist: dict[str, int] = dict.fromkeys(seeds, 0)
    queue: deque[str] = deque(seeds)
    while queue:
        current = queue.popleft()
        if dist[current] >= depth:
            continue
        for caller in callers.get(current, ()):
            if caller not in dist:
                dist[caller] = dist[current] + 1
                queue.append(caller)
    return {k: v for k, v in dist.items() if k not in seed_set}


def compare(base: Graph, head: Graph, depth: int = DEFAULT_DEPTH,
            min_confidence: str = MEDIUM) -> Comparison:
    """Thay đổi giữa `base` và `head` cùng vùng ảnh hưởng của chúng (xem docstring module)."""
    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"độ sâu phải từ 1 đến {MAX_DEPTH}")
    changed = diff_nodes(base, head)
    head_nodes = {n.id: n for n in head.nodes}
    base_nodes = {n.id: n for n in base.nodes}

    modified_defs = [c for c in changed if c.change == MODIFIED and c.kind in _DEFS]
    modified_ids = {c.node_id for c in modified_defs}
    # Class chỉ là gốc khi không method hay hàm lồng nào bên trong nó bị sửa; nếu có thì chính
    # các hàm đó đã là gốc, còn class bị đánh dấu sửa chỉ vì chứa chúng.
    containers_with_edits = _ancestors(head_nodes, modified_ids)
    seeds_head = [c.node_id for c in modified_defs
                  if c.kind != CLASS or c.node_id not in containers_with_edits]
    seeds_base = [c.node_id for c in changed if c.change == REMOVED and c.kind in _DEFS]

    near: dict[str, int] = impacted_by(head, seeds_head, depth, min_confidence)
    for node_id, distance in impacted_by(base, seeds_base, depth, min_confidence).items():
        # Nơi gọi tới thứ đã xoá mà vẫn còn ở bản mới: có thể đã hỏng hoặc phải sửa theo.
        if node_id in head_nodes:
            near[node_id] = min(distance, near.get(node_id, distance))
    for node_id in seeds_head:
        near.pop(node_id, None)  # gốc không tự là "bị ảnh hưởng"

    ordered = sorted(near.items(), key=lambda kv: (kv[1], kv[0]))
    truncated = len(ordered) > MAX_IMPACTED
    items: list[ImpactedNode] = []
    for node_id, distance in ordered[:MAX_IMPACTED]:
        node = head_nodes.get(node_id) or base_nodes.get(node_id)
        if node is not None:
            items.append(ImpactedNode(node.id, node.kind, node.name, node.path, node.line,
                                      distance, node.is_test))

    counts = {ADDED: 0, MODIFIED: 0, REMOVED: 0}
    for c in changed:
        counts[c.change] += 1
    files_only = _module_level_files(changed, head_nodes)
    counts["impacted"] = len(near)
    # Đếm trên toàn bộ vùng ảnh hưởng, không chỉ phần được liệt kê: bài test thường nằm xa nhất
    # nên là thứ bị cắt đầu tiên.
    counts["impacted_tests"] = sum(
        1 for node_id in near
        if (n := head_nodes.get(node_id) or base_nodes.get(node_id)) is not None and n.is_test)
    counts["module_level_files"] = files_only
    changed_truncated = len(changed) > MAX_CHANGED
    if changed_truncated:
        defs = [c for c in changed if c.kind != FILE]
        files = [c for c in changed if c.kind == FILE]
        changed = defs[:MAX_CHANGED] + files[:max(0, MAX_CHANGED - len(defs))]
    return Comparison(changed, items, counts, truncated, depth,
                      changed_truncated=changed_truncated)


def empty_comparison(depth: int = DEFAULT_DEPTH) -> Comparison:
    """Kết quả khi hai commit trùng nhau: không đổi gì, khỏi phải tải và phân tích."""
    zero = {ADDED: 0, MODIFIED: 0, REMOVED: 0, "impacted": 0, "impacted_tests": 0,
            "module_level_files": 0}
    return Comparison([], [], zero, False, depth)


def _ancestors(nodes: dict[str, Node], ids: set[str]) -> set[str]:
    out: set[str] = set()
    for node_id in ids:
        parent = nodes[node_id].parent if node_id in nodes else None
        while parent is not None and parent not in out:
            out.add(parent)
            parent = nodes[parent].parent if parent in nodes else None
    return out


def _module_level_files(changed: list[ChangedNode], head_nodes: dict[str, Node]) -> int:
    """Số file bị sửa mà không có hàm, method hay class nào bên trong cũng bị sửa."""
    # File có hàm hay class nào đổi (thêm, sửa hay xoá) thì không phải "chỉ đổi cấp module".
    with_defs = {c.path for c in changed if c.kind in _DEFS}
    return sum(1 for c in changed
               if c.change == MODIFIED and c.kind == FILE and c.path not in with_defs)


# ---- xem trước khi push: khoảng dòng của git diff -----------------------------------------

Ranges = dict[str, list[tuple[int, int]]]


def parse_unified_diff(text: str) -> Ranges:
    """{đường dẫn file cũ: các khoảng dòng cũ [từ, đến] bị đổi} từ `git diff` (nên dùng `-U0`).

    Khoảng dòng ở bên CŨ vì chúng được đối chiếu với đồ thị của commit gốc. Thêm thuần
    (không xoá dòng nào) lấy dòng liền trước và liền sau điểm chèn, để hàm chứa điểm chèn vẫn
    bị tính là sửa. File mới tạo (`--- /dev/null`) không có node ở bản gốc nên bị bỏ qua."""
    ranges: Ranges = {}
    path: str | None = None
    old_left = new_left = 0  # số dòng còn lại của hunk đang đọc
    for line in text.splitlines():
        if old_left > 0 or new_left > 0:
            # Trong hunk: dòng xoá `-- ghi chú` hay `--- ` không phải tiêu đề file.
            marker = line[:1]
            if marker == "-":
                old_left -= 1
            elif marker == "+":
                new_left -= 1
            elif marker != "\\":  # "\ No newline at end of file" không tính dòng
                old_left -= 1
                new_left -= 1
            continue
        if line.startswith("--- "):
            raw = line[4:].split("\t", 1)[0].strip()
            path = None if raw == "/dev/null" else raw.removeprefix("a/")
        elif line.startswith("@@") and path is not None:
            m = _HUNK.match(line)
            if m is None:
                continue
            start = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            span = (start, start + count - 1) if count > 0 else (start, start + 1)
            old_left = count
            new_left = 1 if m.group(3) is None else int(m.group(3))
            ranges.setdefault(path, []).append(span)
    return ranges


def nodes_in_ranges(graph: Graph, ranges: Ranges) -> list[str]:
    """Hàm, method và class của `graph` có dòng chồng lên một khoảng trong `ranges`, chỉ lấy
    node trong cùng nhất (method thay vì cả class chứa nó), sắp theo id."""
    found: list[Node] = []
    for node in graph.nodes:
        spans = ranges.get(node.path)
        if (node.kind not in _DEFS or not spans or node.line is None
                or node.end_line is None):
            continue
        if any(lo <= node.end_line and hi >= node.line for lo, hi in spans):
            found.append(node)
    parents = {n.parent for n in found}
    return sorted(n.id for n in found if n.id not in parents)
