"""Node trong một repo: thông tin, đồ thị lân cận, impact, code.

ID node có `/` và `::` (ví dụ `app/core.py::Engine.run`) và chỉ duy nhất trong một repo,
nên được truyền qua query `node`, dưới `/repos/{repo_id}`.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, status

from ...analysis.discover.code_reader import read_lines
from ...analysis.graph import CALL_KINDS, DIRECTORY, IMPORTS, MCP
from ...store.queries import (
    MAX_DEPTH,
    MAX_RESULTS,
    get_node,
    impact,
    neighborhood,
    search_nodes,
)
from ..deps import ScopeDep
from ..schemas import (
    CodeOut,
    Confidence,
    EdgeOut,
    GraphOut,
    ImpactItemOut,
    ImpactOut,
    NodeOut,
    RefOut,
)

router = APIRouter(prefix="/repos/{repo_id}", tags=["nodes"])

NodeParam = Query(min_length=1, description="id node, ví dụ app/core.py::Engine.run")
MAX_LIMIT = 2000


@router.get("/search")
def search(scope: ScopeDep, q: str = Query(min_length=1, max_length=200),
           limit: int = Query(default=20, ge=1, le=MAX_RESULTS)) -> list[NodeOut]:
    """Tìm file, class, hàm theo tên (không phân biệt hoa thường)."""
    return [NodeOut.model_validate(n) for n in search_nodes(scope, q, limit)]


@router.get("/node")
def node_info(scope: ScopeDep, node: str = NodeParam) -> NodeOut:
    return NodeOut.model_validate(get_node(scope, node))


@router.get("/graph")
def graph(scope: ScopeDep, node: str = NodeParam,
          depth: int = Query(default=1, ge=1, le=MAX_DEPTH),
          min_confidence: Confidence = "low",
          imports: bool = Query(default=False, description="kèm cạnh IMPORTS"),
          members: bool = Query(default=True,
                                description="class/file: tính cả method, hàm bên trong")) -> GraphOut:
    """Thư mục không có cạnh (chỉ chứa node con), nên trả 400 thay vì đồ thị rỗng."""
    if get_node(scope, node).kind == DIRECTORY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "thư mục không có cạnh: chọn file, class hoặc hàm")
    kinds = CALL_KINDS + (IMPORTS,) if imports else CALL_KINDS
    hood = neighborhood(scope, node, depth, kinds, min_confidence, members)
    return GraphOut(center=NodeOut.model_validate(hood.center), members=hood.members,
                    nodes=[NodeOut.model_validate(n) for n in hood.nodes],
                    edges=[EdgeOut.model_validate(e) for e in hood.edges],
                    refs=[RefOut.model_validate(r) for r in hood.refs])


@router.get("/impact")
def impact_of(scope: ScopeDep, node: str = NodeParam,
              depth: int = Query(default=5, ge=1, le=MAX_DEPTH),
              min_confidence: Confidence = "medium",
              limit: int = Query(default=200, ge=1, le=MAX_LIMIT)) -> ImpactOut:
    result = impact(scope, node, depth, min_confidence)
    affected = result.affected[:limit]
    refs = result.possible_refs[:limit]
    return ImpactOut(
        root=NodeOut.model_validate(result.root), depth=result.depth,
        min_confidence=result.min_confidence, changed_count=len(result.changed),
        affected_total=len(result.affected),
        affected=[ImpactItemOut(node=NodeOut.model_validate(i.node), distance=i.distance)
                  for i in affected],
        possible_refs_total=len(result.possible_refs),
        possible_refs=[RefOut.model_validate(r) for r in refs],
        truncated=len(affected) < len(result.affected) or len(refs) < len(result.possible_refs))


@router.get("/code")
def code(scope: ScopeDep, node: str = NodeParam) -> CodeOut:
    """Code của node, đọc từ thư mục nguồn (không lưu trong DB). File: cả file."""
    info = get_node(scope, node)
    if info.kind == DIRECTORY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "thư mục không có code")
    if info.kind == MCP:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "node MCP là node ảo, không có code")
    start = info.line or 1
    end = None if info.qualname is None else info.end_line
    return CodeOut.model_validate(read_lines(Path(scope.repo.source_path), info.path, start, end))
