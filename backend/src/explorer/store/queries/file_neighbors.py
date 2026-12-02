"""Phụ thuộc ở cấp file: file này dựa vào file nào, và file nào dựa vào nó.

Gộp ba nguồn, vì cạnh IMPORTS một mình không đủ (`from pkg import f` trỏ tới
`pkg/__init__.py` chứ không phải file định nghĩa `f` khi `f` được re-export):

1. cạnh IMPORTS giữa hai file;
2. cạnh CALLS giữa node của hai file khác nhau;
3. đường hai bước qua node MCP ảo: nơi gọi -MCP_CALLS-> node MCP -DISPATCHES-> hàm xử lý.

Ý tưởng lấy từ `graphify_file_neighbors` của Graphify (xem docs/reference-graphify.md); cách
tính và mô hình dữ liệu là của dự án này.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select

from ...analysis.graph import CALLS, DISPATCHES, FILE, IMPORTS, MCP_CALLS
from ...analysis.resolve.confidence import MEDIUM
from ...core.errors import InvalidQueryError
from ...tenancy import RepoScope
from ..models import Edge, Node
from .rows import NodeInfo, allowed_confidence, in_ids
from .tree import get_node


@dataclass(frozen=True, slots=True)
class FileNeighbor:
    file: NodeInfo
    imports: bool  # có cạnh IMPORTS theo chiều của danh sách chứa dòng này
    edge_count: int  # số cạnh gọi phân biệt (nguồn, đích) giữa hai file
    call_site_count: int  # tổng số dòng gọi của các cạnh đó
    via_mcp: bool  # có ít nhất một đường qua node MCP


@dataclass(frozen=True, slots=True)
class FileNeighbors:
    file: NodeInfo
    outgoing: list[FileNeighbor]  # file này phụ thuộc vào các file này
    incoming: list[FileNeighbor]  # các file này phụ thuộc vào file này
    min_confidence: str


@dataclass(slots=True)
class _Acc:
    imports: bool = False
    edges: int = 0
    sites: int = 0
    via_mcp: bool = False


def file_neighbors(scope: RepoScope, file_id: str, min_confidence: str = MEDIUM) -> FileNeighbors:
    """`min_confidence` lọc cạnh gọi (một lời gọi ambiguous tạo nhiều cạnh low tới các file
    khác nhau, đếm hết sẽ báo phụ thuộc giả). Cạnh IMPORTS không có mức tin cậy nên luôn
    được tính."""
    center = get_node(scope, file_id)
    if center.kind != FILE:
        raise InvalidQueryError("chỉ tính file lân cận cho node file")
    confidence = allowed_confidence(min_confidence)
    s, t, r = scope.session, scope.tenant_id, scope.repo_id
    mine = (Edge.tenant_id == t, Edge.repo_id == r)
    ok = or_(Edge.confidence.is_(None), Edge.confidence.in_(confidence))
    direct = or_(Edge.kind == IMPORTS, (Edge.kind == CALLS) & ok)

    # Truy vấn theo danh sách id (dùng khóa chính và index theo target), không join bảng
    # nodes với điều kiện OR: cách đó khiến Postgres quét toàn bộ cạnh của repo lớn.
    own = set(s.scalars(select(Node.id).where(
        Node.tenant_id == t, Node.repo_id == r, Node.path == file_id)))
    own_ids = sorted(own)
    cols = (Edge.kind, Edge.lines, Edge.source_id, Edge.target_id)
    leaving = s.execute(select(*cols).where(
        *mine, direct, in_ids(Edge.source_id, own_ids))).all()
    arriving = s.execute(select(*cols).where(
        *mine, direct, in_ids(Edge.target_id, own_ids))).all()

    # Qua node MCP: nơi gọi -MCP_CALLS-> node MCP -DISPATCHES-> hàm xử lý.
    calls_out = s.execute(select(Edge.source_id, Edge.target_id, Edge.lines).where(
        *mine, ok, Edge.kind == MCP_CALLS, in_ids(Edge.source_id, own_ids))).all()
    handlers_out = s.execute(select(Edge.source_id, Edge.target_id).where(
        *mine, ok, Edge.kind == DISPATCHES,
        in_ids(Edge.source_id, sorted({c[1] for c in calls_out})))).all()
    handlers_in = s.execute(select(Edge.source_id, Edge.target_id).where(
        *mine, ok, Edge.kind == DISPATCHES, in_ids(Edge.target_id, own_ids))).all()
    calls_in = s.execute(select(Edge.source_id, Edge.target_id, Edge.lines).where(
        *mine, ok, Edge.kind == MCP_CALLS,
        in_ids(Edge.target_id, sorted({h[0] for h in handlers_in})))).all()

    others = ({e[3] for e in leaving} | {e[2] for e in arriving}
              | {h[1] for h in handlers_out} | {c[0] for c in calls_in}) - own
    # `path` của node là file chứa nó (với node file là chính nó, với node MCP là rỗng).
    path_of = {i: path for i, path in s.execute(select(Node.id, Node.path).where(
        Node.tenant_id == t, Node.repo_id == r, in_ids(Node.id, sorted(others))))}

    out: dict[str, _Acc] = {}
    inc: dict[str, _Acc] = {}

    def _acc(accs: dict[str, _Acc], other_id: str) -> _Acc | None:
        other_file = path_of.get(other_id)
        if not other_file or other_file == file_id:
            return None
        return accs.setdefault(other_file, _Acc())

    def _direct(accs: dict[str, _Acc], kind: str, lines: list[int], other_id: str) -> None:
        acc = _acc(accs, other_id)
        if acc is None:
            return
        if kind == IMPORTS:
            acc.imports = True
        else:
            acc.edges += 1
            acc.sites += len(lines or [])

    for kind, lines, _source_id, target_id in leaving:
        _direct(out, kind, lines, target_id)
    for kind, lines, source_id, _target_id in arriving:
        _direct(inc, kind, lines, source_id)

    # Đếm theo cạnh MCP_CALLS phía nơi gọi; một cạnh dẫn tới nhiều hàm xử lý trong cùng một
    # file chỉ đếm một lần.
    handlers_of: dict[str, set[str]] = {}
    for mcp_id, handler_id in handlers_out:
        handlers_of.setdefault(mcp_id, set()).add(handler_id)
    seen: set[tuple[str, str, str]] = set()
    for caller_id, mcp_id, lines in calls_out:
        for handler_id in sorted(handlers_of.get(mcp_id, ())):
            acc = _acc(out, handler_id)
            key = (caller_id, mcp_id, path_of.get(handler_id, ""))
            if acc is None or key in seen:
                continue
            seen.add(key)
            acc.edges += 1
            acc.sites += len(lines or [])
            acc.via_mcp = True
    served = {mcp_id for mcp_id, _ in handlers_in}
    for caller_id, mcp_id, lines in calls_in:
        acc = _acc(inc, caller_id) if mcp_id in served else None
        if acc is None:
            continue
        acc.edges += 1
        acc.sites += len(lines or [])
        acc.via_mcp = True

    ids = sorted(set(out) | set(inc))
    files = {n.id: NodeInfo.of(n) for n in s.scalars(select(Node).where(
        Node.tenant_id == t, Node.repo_id == r, in_ids(Node.id, ids)))}

    def _rows(accs: dict[str, _Acc]) -> list[FileNeighbor]:
        return [FileNeighbor(files[i], a.imports, a.edges, a.sites, a.via_mcp)
                for i, a in sorted(accs.items()) if i in files]

    return FileNeighbors(center, _rows(out), _rows(inc), min_confidence)
