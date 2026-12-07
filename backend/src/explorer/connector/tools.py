"""Tool chỉ đọc của MCP connector, viết độc lập với SDK để test được trực tiếp.

Mỗi tool nhận phiên DB, người gọi (`McpPrincipal`) và tham số đã kiểm kiểu, trả dict JSON. Lỗi
người dùng sửa được (repo hay node không có, tham số sai, gói chưa có tính năng) ném `ToolError`
với thông điệp hành động được; server.py đổi thành kết quả `isError`.

Nguyên tắc (docs/design/mcp-server.md, mục 5):
- Chỉ trả định danh, đường dẫn tương đối, số dòng và số đếm. Không trả mã nguồn hay docstring:
  chuỗi lấy từ code của khách có thể chứa câu nhắm vào Claude (prompt injection gián tiếp), nên
  chỉ để trong trường dữ liệu và cắt ngắn.
- Repo đi qua `tenancy.open_repo` (kiểm tenant và quyền xem); truy vấn dùng lại
  `store/queries`, không viết SQL mới ở đây.
- Kết quả có trần số phần tử, kèm tổng số và cờ `truncated`.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..analysis.graph import CALL_KINDS, DIRECTORY
from ..core.errors import InvalidQueryError, NotFoundError, PlanLimitError
from ..core.plans import check_depth
from ..store.models import Repo
from ..store.queries import children, get_node, neighborhood, search_nodes
from ..store.queries.rows import EdgeInfo, NodeInfo
from ..tenancy import RepoScope, list_repos, open_repo
from .oauth_store import SCOPE_GRAPH
from .principal import McpPrincipal

MAX_TEXT = 300  # độ dài tối đa của một chuỗi lấy từ code của khách
MAX_SEARCH = 50
MAX_CHILDREN = 200
MAX_GRAPH_NODES = 200
MAX_GRAPH_EDGES = 500
CONFIDENCES = ("high", "medium", "low")

NEIGHBOR_LIMITATIONS = [
    "Cạnh gọi được suy ra tĩnh từ tên (heuristic), kèm mức tin cậy high/medium/low.",
    "Lời gọi động (qua tham số, callback, getattr) và lời gọi từ framework không có trong đồ thị.",
    "Lời gọi khớp hơn 5 ứng viên không thành cạnh.",
]


class ToolError(Exception):
    """Lỗi người gọi sửa được; thông điệp hiển thị cho Claude."""


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + "…"


def node_dict(n: NodeInfo) -> dict[str, Any]:
    return {"id": _text(n.id), "kind": n.kind, "name": _text(n.name), "path": _text(n.path),
            "line": n.line, "end_line": n.end_line, "is_test": n.is_test}


def edge_dict(e: EdgeInfo) -> dict[str, Any]:
    return {"source": _text(e.source), "target": _text(e.target), "kind": e.kind,
            "confidence": e.confidence, "lines": e.lines[:20]}


def _require_scope(p: McpPrincipal, scope: str) -> None:
    if scope not in p.scopes:
        raise ToolError(f"Token chưa được cấp quyền {scope}. Kết nối lại connector và đồng ý "
                        "quyền này.")


def _repo_dict(r: Repo) -> dict[str, Any]:
    return {"id": str(r.id), "name": _text(r.name), "status": r.status,
            "scanned_at": r.scanned_at.isoformat() if r.scanned_at else None,
            "commit_sha": r.commit_sha}


def _open(db: Session, p: McpPrincipal, repo: str) -> RepoScope:
    """`repo` là UUID hoặc tên (không phân biệt hoa thường) trong các repo người gọi xem được."""
    key = (repo or "").strip()
    if not key:
        raise ToolError("Thiếu tham số repo. Dùng list_repos để xem các repo.")
    try:
        return open_repo(db, p.context, uuid.UUID(key))
    except ValueError:
        pass
    except NotFoundError:
        raise ToolError(f"Không tìm thấy repo {key!r}. Dùng list_repos để xem các repo.") from None
    matches = [r for r in list_repos(db, p.context) if r.name.lower() == key.lower()]
    if not matches:
        raise ToolError(f"Không tìm thấy repo {key!r}. Dùng list_repos để xem các repo.")
    if len(matches) > 1:
        ids = ", ".join(str(r.id) for r in matches)
        raise ToolError(f"Có nhiều repo tên {key!r}; truyền id thay cho tên: {ids}.")
    return open_repo(db, p.context, matches[0].id)


def _node(scope: RepoScope, node: str) -> NodeInfo:
    try:
        return get_node(scope, (node or "").strip())
    except NotFoundError:
        raise ToolError(f"Không tìm thấy node {node!r} trong repo. Dùng search_nodes để tìm id "
                        "(ví dụ app/core.py::Engine.run).") from None


def list_repos_tool(db: Session, p: McpPrincipal) -> dict[str, Any]:
    _require_scope(p, SCOPE_GRAPH)
    repos = list_repos(db, p.context)
    return {"workspace": _text(p.tenant_name), "repos": [_repo_dict(r) for r in repos]}


def search_nodes_tool(db: Session, p: McpPrincipal, repo: str, query: str,
                      limit: int = 20) -> dict[str, Any]:
    _require_scope(p, SCOPE_GRAPH)
    text = (query or "").strip()
    if not text or len(text) > 200:
        raise ToolError("query phải có từ 1 tới 200 ký tự.")
    if not 1 <= limit <= MAX_SEARCH:
        raise ToolError(f"limit phải trong khoảng 1..{MAX_SEARCH}.")
    scope = _open(db, p, repo)
    found = search_nodes(scope, text, limit)
    return {"repo": str(scope.repo_id), "results": [node_dict(n) for n in found]}


def get_node_tool(db: Session, p: McpPrincipal, repo: str, node: str) -> dict[str, Any]:
    _require_scope(p, SCOPE_GRAPH)
    scope = _open(db, p, repo)
    info = _node(scope, node)
    kids = children(scope, info.id)
    return {"repo": str(scope.repo_id), "node": node_dict(info),
            "parent_id": _text(info.parent_id), "children_total": len(kids),
            "children": [node_dict(c) for c in kids[:MAX_CHILDREN]],
            "truncated": len(kids) > MAX_CHILDREN}


def get_neighbors_tool(db: Session, p: McpPrincipal, repo: str, node: str, depth: int = 1,
                       min_confidence: str = "medium") -> dict[str, Any]:
    """Nơi gọi và nơi được gọi quanh một node, theo cạnh gọi (CALL_KINDS)."""
    _require_scope(p, SCOPE_GRAPH)
    if min_confidence not in CONFIDENCES:
        raise ToolError("min_confidence phải là high, medium hoặc low.")
    if depth < 1:
        raise ToolError("depth phải từ 1 trở lên.")
    try:
        check_depth(p.plan, depth)
    except PlanLimitError as exc:
        raise ToolError(str(exc)) from None
    scope = _open(db, p, repo)
    center = _node(scope, node)
    if center.kind == DIRECTORY:
        raise ToolError("Thư mục không có cạnh gọi: chọn file, class hoặc hàm.")
    try:
        hood = neighborhood(scope, center.id, depth, CALL_KINDS, min_confidence, True)
    except InvalidQueryError as exc:
        raise ToolError(str(exc)) from None
    members = set(hood.members)
    nodes = [n for n in hood.nodes if n.id not in members]
    return {
        "repo": str(scope.repo_id), "center": node_dict(hood.center),
        "members_total": len(hood.members), "depth": depth, "min_confidence": min_confidence,
        "nodes_total": len(nodes), "nodes": [node_dict(n) for n in nodes[:MAX_GRAPH_NODES]],
        "edges_total": len(hood.edges),
        "edges": [edge_dict(e) for e in hood.edges[:MAX_GRAPH_EDGES]],
        "ambiguous_calls_total": len(hood.refs),
        "truncated": len(nodes) > MAX_GRAPH_NODES or len(hood.edges) > MAX_GRAPH_EDGES,
        "limitations": NEIGHBOR_LIMITATIONS,
    }
