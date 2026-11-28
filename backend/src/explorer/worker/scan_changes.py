"""So sánh đồ thị cũ và mới của một repo khi quét lại, ghi node thêm, sửa, xoá.

Đồ thị được ghi đè toàn bộ mỗi lần quét (graph_buffer/writer.py, chưa có generation), nên
phải chụp danh sách node cũ trước khi ghi. Chỉ so file, class, hàm, method (có hash thân,
analysis/fingerprint.py); thư mục và node MCP không so.

- Thêm: id có ở bản mới, không có ở bản cũ.
- Xoá: id có ở bản cũ, không có ở bản mới.
- Sửa: id có ở cả hai bản và hash thân khác nhau. Bản cũ chưa có hash (quét trước pipeline 6)
  thì không biết node nào đã sửa: `modified_known = False`.

Giới hạn (trả kèm API trong `limitations`):

- ID node là đường dẫn cộng tên, nên đổi tên hay chuyển hàm sang file khác hiện thành một
  node xoá và một node thêm.
- Sửa comment hay docstring cũng tính là sửa.
- Sửa một method thì class chứa nó (và file chứa nó) cũng tính là sửa.
- Hai bản quét bằng hai phiên bản pipeline khác nhau có thể khác nhau vì pipeline đổi chứ
  không phải vì code đổi.

Lần quét đầu tiên của repo không có gì để so: `baseline = True`, không ghi dòng nào.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, insert, select

from ..analysis.fingerprint import FINGERPRINT_KINDS
from ..analysis.graph import PIPELINE_VERSION, Graph
from ..store.models import Node, ScanChange
from ..tenancy import RepoScope

ADDED, MODIFIED, REMOVED = "added", "modified", "removed"


@dataclass(frozen=True, slots=True)
class OldNode:
    kind: str
    name: str
    path: str
    line: int | None
    body_hash: str | None


@dataclass(frozen=True, slots=True)
class Previous:
    """Đồ thị đang có trong DB trước lần quét này."""

    nodes: dict[str, OldNode]
    commit: str | None
    pipeline: str | None


def snapshot(scope: RepoScope) -> Previous:
    """Chụp node của đồ thị hiện có. Phải gọi trước `write_graph` trong cùng giao dịch."""
    rows = scope.session.execute(
        select(Node.id, Node.kind, Node.name, Node.path, Node.line, Node.body_hash)
        .where(Node.tenant_id == scope.tenant_id, Node.repo_id == scope.repo_id,
               Node.kind.in_(FINGERPRINT_KINDS))).all()
    nodes = {r[0]: OldNode(r[1], r[2], r[3], r[4], r[5]) for r in rows}
    return Previous(nodes, scope.repo.commit_sha, scope.repo.pipeline_version)


def diff(previous: Previous, graph: Graph) -> list[dict[str, Any]]:
    """Các dòng `scan_changes` (chưa có tenant_id/repo_id), sắp theo id."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in graph.nodes:
        if node.kind not in FINGERPRINT_KINDS:
            continue
        seen.add(node.id)
        old = previous.nodes.get(node.id)
        if old is None:
            change = ADDED
        elif old.body_hash and node.body_hash and old.body_hash != node.body_hash:
            change = MODIFIED
        else:
            continue
        rows.append({"node_id": node.id, "change": change, "kind": node.kind,
                     "name": node.name, "path": node.path, "line": node.line})
    for node_id, old in previous.nodes.items():
        if node_id not in seen:
            rows.append({"node_id": node_id, "change": REMOVED, "kind": old.kind,
                         "name": old.name, "path": old.path, "line": old.line})
    rows.sort(key=lambda r: r["node_id"])
    return rows


def record_changes(scope: RepoScope, previous: Previous, graph: Graph,
                   new_commit: str | None) -> dict[str, Any]:
    """Thay các dòng `scan_changes` của repo bằng kết quả so sánh và trả tóm tắt để ghi vào
    `repos.changes_summary`. Không commit."""
    session, t, r = scope.session, scope.tenant_id, scope.repo_id
    session.execute(delete(ScanChange).where(ScanChange.tenant_id == t,
                                             ScanChange.repo_id == r))
    baseline = not previous.nodes
    rows = [] if baseline else diff(previous, graph)
    if rows:
        session.execute(insert(ScanChange).execution_options(render_nulls=True),
                        [{"tenant_id": t, "repo_id": r, **row} for row in rows])
    counts = {ADDED: 0, MODIFIED: 0, REMOVED: 0}
    for row in rows:
        counts[row["change"]] += 1
    return {
        "baseline": baseline,
        "from_commit": None if baseline else previous.commit,
        "to_commit": new_commit,
        "from_pipeline": None if baseline else previous.pipeline,
        "to_pipeline": PIPELINE_VERSION,
        # Bản cũ có hash thì mới biết node nào sửa (quét từ pipeline 6 trở đi).
        "modified_known": not baseline and any(o.body_hash for o in previous.nodes.values()),
        "counts": counts,
    }
