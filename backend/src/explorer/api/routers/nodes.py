"""Node trong một repo: thông tin, đồ thị lân cận, impact, code.

ID node có `/` và `::` (ví dụ `app/core.py::Engine.run`) và chỉ duy nhất trong một repo,
nên được truyền qua query `node`, dưới `/repos/{repo_id}`.

Quyền theo gói (core.plans): call graph, cây, tìm kiếm, file lân cận và code mở cho mọi gói
nhưng độ sâu bị giới hạn; impact, tests-for, trace, changes, architecture và dead-code cần
gói có tính năng tương ứng. Kiểm tra gói chạy trước truy vấn để không tốn công khi bị chặn.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from ...analysis.graph import (
    CALL_KINDS,
    DIRECTORY,
    IMPORTS,
    INHERITS,
    MCP,
    OVERRIDES,
    REFERENCES,
)
from ...core.plans import check_depth, require_feature
from ...store.queries import (
    MAX_DEPTH,
    MAX_PATHS,
    MAX_RESULTS,
    FileChange,
    ImpactItem,
    architecture,
    changes,
    dead_code,
    file_neighbors,
    get_node,
    impact,
    neighborhood,
    search_nodes,
    tests_for,
    trace,
)
from ..code_source import read_code
from ..deps import PlanDep, ScopeDep
from ..schemas import (
    ArchitectureOut,
    ChangesIn,
    ChangesOut,
    CodeOut,
    Confidence,
    DeadCodeOut,
    EdgeOut,
    FileNeighborsOut,
    GraphOut,
    ImpactItemOut,
    ImpactOut,
    NodeOut,
    RefOut,
    TestItemOut,
    TestsForOut,
    TraceOut,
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
def graph(scope: ScopeDep, plan: PlanDep, node: str = NodeParam,
          depth: int = Query(default=1, ge=1, le=MAX_DEPTH),
          min_confidence: Confidence = "low",
          imports: bool = Query(default=False, description="kèm cạnh IMPORTS"),
          inherits: bool = Query(default=False, description="kèm cạnh INHERITS"),
          overrides: bool = Query(default=False,
                                  description="kèm cạnh OVERRIDES (method ghi đè hoặc cài đặt "
                                              "method của lớp cha, interface)"),
          references: bool = Query(default=False,
                                   description="kèm cạnh REFERENCES (hàm truyền như giá trị)"),
          members: bool = Query(default=True,
                                description="class/file: tính cả method, hàm bên trong")) -> GraphOut:
    """Thư mục không có cạnh (chỉ chứa node con), nên trả 400 thay vì đồ thị rỗng."""
    check_depth(plan, depth)
    if get_node(scope, node).kind == DIRECTORY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "thư mục không có cạnh: chọn file, class hoặc hàm")
    extra = ((IMPORTS, imports), (INHERITS, inherits), (OVERRIDES, overrides),
             (REFERENCES, references))
    kinds = CALL_KINDS + tuple(kind for kind, wanted in extra if wanted)
    hood = neighborhood(scope, node, depth, kinds, min_confidence, members)
    return GraphOut(center=NodeOut.model_validate(hood.center), members=hood.members,
                    nodes=[NodeOut.model_validate(n) for n in hood.nodes],
                    edges=[EdgeOut.model_validate(e) for e in hood.edges],
                    refs=[RefOut.model_validate(r) for r in hood.refs])


@router.get("/impact")
def impact_of(scope: ScopeDep, plan: PlanDep, node: str = NodeParam,
              depth: int = Query(default=5, ge=1, le=MAX_DEPTH),
              min_confidence: Confidence = "medium",
              limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
              follow_overrides: bool = Query(
                  default=True, description="đi qua method ghi đè (OVERRIDES) tới nơi gọi "
                                            "method của interface hoặc lớp cha")) -> ImpactOut:
    require_feature(plan, "impact")
    check_depth(plan, depth)
    result = impact(scope, node, depth, min_confidence, follow_overrides)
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
        truncated=len(affected) < len(result.affected) or len(refs) < len(result.possible_refs),
        affected_tests_total=result.affected_tests_total,
        affected_entries=result.affected_entries)


@router.get("/file-neighbors")
def file_neighbors_of(scope: ScopeDep, node: str = NodeParam,
                      min_confidence: Confidence = "medium") -> FileNeighborsOut:
    """File mà `node` phụ thuộc vào và file phụ thuộc vào nó, gộp IMPORTS, CALLS và đường
    qua node MCP. `node` phải là file, nếu không trả 400."""
    return FileNeighborsOut.model_validate(file_neighbors(scope, node, min_confidence))


@router.get("/tests-for")
def tests_for_node(scope: ScopeDep, plan: PlanDep, node: str = NodeParam,
                   depth: int = Query(default=5, ge=1, le=MAX_DEPTH),
                   min_confidence: Confidence = "medium",
                   limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
                   follow_overrides: bool = Query(
                       default=True, description="tính cả test gọi method của interface "
                                                 "hoặc lớp cha mà node ghi đè"),
                   ) -> TestsForOut:
    """Bài test đi tới `node` (và mọi node bên trong) qua cạnh gọi. Liên kết tĩnh, không
    phải độ phủ khi chạy: xem `limitations` trong kết quả."""
    require_feature(plan, "tests_for")
    check_depth(plan, depth)
    result = tests_for(scope, node, depth, min_confidence, follow_overrides)
    tests = result.tests[:limit]
    return TestsForOut(
        root=NodeOut.model_validate(result.root), depth=result.depth,
        min_confidence=result.min_confidence, total=result.total,
        tests=[TestItemOut.model_validate(item) for item in tests],
        truncated=len(tests) < result.total, limitations=list(result.limitations))


@router.get("/trace")
def trace_path(scope: ScopeDep, plan: PlanDep,
               source: str = Query(min_length=1, description="id node nguồn"),
               target: str = Query(min_length=1, description="id node đích"),
               depth: int = Query(default=5, ge=1, le=MAX_DEPTH),
               min_confidence: Confidence = "medium",
               k_paths: int = Query(default=5, ge=1, le=MAX_PATHS),
               follow_overrides: bool = Query(
                   default=True, description="đi từ method của interface hoặc lớp cha sang "
                                             "method ghi đè nó")) -> TraceOut:
    """Tối đa `k_paths` đường gọi ngắn nhất từ `source` tới `target`. Thư mục, hoặc nguồn
    và đích chứa nhau, trả 400."""
    require_feature(plan, "trace")
    check_depth(plan, depth)
    return TraceOut.model_validate(trace(scope, source, target, depth, min_confidence, k_paths,
                                         follow_overrides))


@router.get("/architecture")
def architecture_of(scope: ScopeDep, plan: PlanDep, min_confidence: Confidence = "medium",
                    limit: int = Query(default=20, ge=1, le=200)) -> ArchitectureOut:
    """Tổng quan repo: số node và cạnh, điểm nóng theo fan-in, vòng import, điểm vào."""
    require_feature(plan, "architecture")
    return ArchitectureOut.model_validate(architecture(scope, min_confidence, limit))


@router.get("/dead-code")
def dead_code_of(scope: ScopeDep, plan: PlanDep,
                 limit: int = Query(default=200, ge=1, le=MAX_LIMIT)) -> DeadCodeOut:
    """Hàm và method không có lời gọi nào tới trong đồ thị. Chỉ là ứng viên để xem lại:
    đọc `limitations` trước khi xóa gì."""
    require_feature(plan, "dead_code")
    result = dead_code(scope)
    shown = result.candidates[:limit]
    return DeadCodeOut(total=result.total,
                       candidates=[NodeOut.model_validate(n) for n in shown],
                       truncated=len(shown) < result.total,
                       limitations=list(result.limitations))


@router.post("/changes")
def changes_of(scope: ScopeDep, plan: PlanDep, body: ChangesIn) -> ChangesOut:
    """Từ các dòng đã sửa (ví dụ lấy từ `git diff --unified=0`) tới node bị sửa, vùng ảnh
    hưởng và bài test liên quan. Số dòng phải khớp với phiên bản đã quét."""
    require_feature(plan, "impact")
    check_depth(plan, body.depth)
    result = changes(scope, [FileChange(f.path, tuple(f.lines)) for f in body.files],
                     body.depth, body.min_confidence, body.follow_overrides)
    affected = result.affected[:body.limit]
    tests = result.affected_tests[:body.limit]

    def items(rows: list[ImpactItem]) -> list[ImpactItemOut]:
        return [ImpactItemOut(node=NodeOut.model_validate(i.node), distance=i.distance)
                for i in rows]

    return ChangesOut(
        depth=result.depth, min_confidence=result.min_confidence,
        changed=[NodeOut.model_validate(n) for n in result.changed],
        unknown_files=result.unknown_files, affected_total=len(result.affected),
        affected=items(affected), affected_tests_total=len(result.affected_tests),
        affected_tests=items(tests),
        changed_tests=[NodeOut.model_validate(n) for n in result.changed_tests],
        affected_entries=result.affected_entries,
        truncated=(len(affected) < len(result.affected)
                   or len(tests) < len(result.affected_tests)))


@router.get("/code")
def code(scope: ScopeDep, node: str = NodeParam) -> CodeOut:
    """Code của node, đọc từ nguồn của repo (không lưu trong DB). File: cả file."""
    info = get_node(scope, node)
    if info.kind == DIRECTORY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "thư mục không có code")
    if info.kind == MCP:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "node MCP là node ảo, không có code")
    start = info.line or 1
    end = None if info.qualname is None else info.end_line
    return CodeOut.model_validate(read_code(scope.session, scope.repo, info.path, start, end))
