"""Đồ thị của một repo: node (thư mục, file, class, hàm, method), cạnh CALLS, IMPORTS
và ref (lời gọi có quá nhiều ứng viên để vẽ thành cạnh).

ID node ổn định, dựa trên đường dẫn và tên đầy đủ theo phạm vi, không chứa số dòng:
- thư mục: đường dẫn tương đối (`pkg/sub`), gốc repo là `.`;
- file: đường dẫn tương đối (`pkg/sub/mod.py`);
- class, hàm, method: `<file>::<tên trong file>` (`pkg/sub/mod.py::Foo.bar`);
- tool, resource, prompt MCP (node ảo, không nằm trong cây thư mục): `mcp:<loại>:<khóa>`, ví
  dụ `mcp:tool:get_weather`, `mcp:resource:server://info`.

Quan hệ chứa (thư mục > file > class > method) nằm ở `Node.parent`, không thành cạnh.

Lời gọi MCP (`session.call_tool("x")`, `read_resource("uri")`, `get_prompt("x")`) đi qua giao
thức, không phải lời gọi Python. Đồ thị nối qua node MCP: nơi gọi -MCP_CALLS-> `mcp:tool:x`
-DISPATCHES-> hàm `@mcp.tool()` tên "x". Chiều cạnh theo luồng gọi, nên đồ thị gọi và impact đi
xuyên qua node MCP như một lời gọi thường. Xem `parsing/python/mcp.py`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any

from .parsing.python import CLASS, FUNCTION, METHOD, Call, FileResult
from .parsing.python.mcp import CLIENT_METHODS as MCP_CLIENT_METHODS
from .parsing.python.mcp import RESOURCE, uri_matches
from .resolve import HIGH, KINDS, MEDIUM, RESOLVED, RepoIndex, Resolution, confidence
from .resolve.confidence import rank
from .test_detection import UNITTEST_BASE_SUFFIX, is_test_case, is_unittest_case

ROOT_ID = "."

DIRECTORY = "directory"
FILE = "file"
MCP = "mcp"  # node ảo: tool, resource hoặc prompt MCP theo khóa

CALLS = "CALLS"
IMPORTS = "IMPORTS"
MCP_CALLS = "MCP_CALLS"  # nơi gọi `call_tool("x")`, `read_resource("uri")`... -> node MCP
DISPATCHES = "DISPATCHES"  # node MCP -> hàm đăng ký với server cho khóa đó
# Hàm test hoặc fixture -> fixture pytest mà nó yêu cầu qua tên tham số. pytest gọi fixture
# thay cho hàm đó, nên về luồng chạy đây là một lời gọi.
USES_FIXTURE = "USES_FIXTURE"
INHERITS = "INHERITS"  # class -> lớp cha trong repo
# Nơi dùng -> hàm của repo được truyền như giá trị (callback, `Depends(f)`, `return f`).
# Không phải lời gọi nên không nằm trong CALL_KINDS; cho biết hàm có được dùng.
REFERENCES = "REFERENCES"
# Chỉ nhận tham chiếu tìm được qua phạm vi hoặc import; không đoán theo tên toàn repo.
_REFERENCE_VIA = frozenset({"scope", "import", "star_import"})
# Các loại cạnh "gọi" mà đồ thị gọi và impact đi theo.
CALL_KINDS = (CALLS, MCP_CALLS, DISPATCHES, USES_FIXTURE)
# Tăng khi thay đổi làm đồ thị của cùng một mã nguồn khác đi; lưu theo từng lần quét.
PIPELINE_VERSION = "3"

_FIXTURE_DECORATORS = frozenset({
    "pytest.fixture", "fixture", "pytest_asyncio.fixture", "pytest.yield_fixture"})
CONFTEST = "conftest.py"


def mcp_node_id(kind: str, key: str) -> str:
    return f"mcp:{kind}:{key}"

# Lời gọi ambiguous có nhiều ứng viên hơn ngưỡng này không tạo cạnh mà thành `Ref`:
# `obj.get()` khớp hàng chục method `get` sẽ làm nhiễu đồ thị và impact.
MAX_AMBIGUOUS_CANDIDATES = 5


@dataclass(slots=True)
class Node:
    id: str
    kind: str  # DIRECTORY | FILE | CLASS | FUNCTION | METHOD | MCP
    name: str
    path: str  # thư mục hoặc file chứa node, tương đối với gốc repo
    parent: str | None  # None với gốc repo
    qualname: str | None = None  # tên trong file, chỉ với class/hàm/method
    line: int | None = None
    end_line: int | None = None
    has_error: bool = False  # chỉ với file: tree-sitter gặp lỗi cú pháp
    decorators: list[str] = field(default_factory=list)  # chỉ với class/hàm/method
    is_test: bool = False  # bài test của pytest hoặc unittest, xem test_detection


@dataclass(slots=True)
class Edge:
    source: str
    target: str
    # CALLS | IMPORTS | MCP_CALLS | DISPATCHES | USES_FIXTURE | INHERITS | REFERENCES
    kind: str
    confidence: str | None = None  # high | medium | low; None với IMPORTS, INHERITS
    lines: list[int] = field(default_factory=list)  # dòng gọi trong file nguồn (CALLS)


@dataclass(slots=True)
class Ref:
    """Lời gọi ambiguous không vẽ thành cạnh: "có thể gọi một trong các ứng viên"."""

    source: str  # node gọi
    line: int
    name: str  # tên được gọi, ví dụ "get" với obj.get()
    via: str
    candidates: list[str]  # id node ứng viên, đã sắp xếp


@dataclass(slots=True)
class Graph:
    repo: str
    nodes: list[Node]
    edges: list[Edge]
    refs: list[Ref]
    stats: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"repo": self.repo, "stats": self.stats,
                "nodes": [asdict(n) for n in self.nodes],
                "edges": [asdict(e) for e in self.edges],
                "refs": [asdict(r) for r in self.refs]}


def def_node_id(rel_path: str, qualname: str) -> str:
    return f"{rel_path}::{qualname}"


class _Builder:
    def __init__(self, repo: str) -> None:
        self.nodes: dict[str, Node] = {ROOT_ID: Node(ROOT_ID, DIRECTORY, repo, "", None)}
        self.edges: dict[tuple[str, str, str], Edge] = {}
        self.refs: list[Ref] = []
        self.module_file: dict[str, str] = {}  # module_id -> id node file
        self.fixtures: dict[str, dict[str, str]] = {}  # xem index_fixtures
        self.def_node: dict[str, str] = {}  # id định nghĩa toàn repo -> id node
        self.local_defs: dict[str, dict[str, str]] = {}  # rel_path -> {id định nghĩa: id node}
        self.mcp_handled: dict[str, set[str]] = {}  # loại MCP -> khóa có hàm xử lý trong repo

    def _directory(self, path: PurePosixPath) -> str:
        if str(path) in ("", "."):
            return ROOT_ID
        node_id = path.as_posix()
        if node_id not in self.nodes:
            parent = self._directory(path.parent)
            self.nodes[node_id] = Node(node_id, DIRECTORY, path.name, node_id, parent)
        return node_id

    def add_file(self, fr: FileResult) -> None:
        rel = PurePosixPath(fr.rel_path)
        parent = self._directory(rel.parent)
        self.nodes[fr.rel_path] = Node(fr.rel_path, FILE, rel.name, fr.rel_path, parent,
                                       line=1, end_line=fr.lines, has_error=fr.has_error)
        # Giống RepoIndex: hai file cùng module_id (a.py và a/__init__.py) thì giữ file đầu.
        self.module_file.setdefault(fr.module_id, fr.rel_path)
        local = self.local_defs.setdefault(fr.rel_path, {})
        prefix = len(fr.module_id) + 1
        for d in fr.definitions:
            if d.id in local:
                continue  # định nghĩa lại cùng tên trong cùng phạm vi: giữ cái đầu
            qualname = d.id[prefix:]
            node_id = def_node_id(fr.rel_path, qualname)
            parent_id = fr.rel_path if d.parent_id == fr.module_id else local[d.parent_id]
            self.nodes[node_id] = Node(node_id, d.kind, d.name, fr.rel_path, parent_id,
                                       qualname=qualname, line=d.line, end_line=d.end_line,
                                       decorators=list(d.decorators))
            local[d.id] = node_id
            self.def_node.setdefault(d.id, node_id)
            if d.mcp_handler is not None:
                # Server MCP gọi hàm khi nhận lời gọi tới khóa này: chắc chắn theo decorator.
                h = d.mcp_handler
                self.mcp_handled.setdefault(h.kind, set()).add(h.key)
                self._edge(self._mcp(h.kind, h.key), node_id, DISPATCHES, HIGH)

    def _mcp(self, kind: str, key: str) -> str:
        node_id = mcp_node_id(kind, key)
        if node_id not in self.nodes:
            self.nodes[node_id] = Node(node_id, MCP, key, "", None)
        return node_id

    def add_mcp_call(self, fr: FileResult, call: Call) -> None:
        """`x.call_tool("name")`, `x.read_resource("uri")`, `x.get_prompt("name")`: cạnh tới
        node MCP. Tin cậy vừa: nhận ra theo tên method và khóa literal, không kiểm tra `x` là
        ClientSession. Gọi sau khi đã thêm mọi file, để khớp URI với mẫu resource trong repo."""
        kind = MCP_CLIENT_METHODS.get(call.chain[-1]) if len(call.chain) >= 2 else None
        if kind is None or not call.first_str:
            return
        keys = [call.first_str]
        if kind == RESOURCE:
            # `read_resource("weather://Hanoi")` khớp resource `weather://{city}`. Không khớp
            # resource nào trong repo: node theo URI cụ thể (server ngoài repo).
            keys = sorted(k for k in self.mcp_handled.get(RESOURCE, set())
                          if uri_matches(k, call.first_str)) or keys
        source = self._scope_node(fr, call.caller_id)
        for key in keys:
            self._edge(source, self._mcp(kind, key), MCP_CALLS, MEDIUM, call.line)

    def _scope_node(self, fr: FileResult, scope_id: str) -> str:
        if scope_id == fr.module_id:
            return fr.rel_path
        return self.local_defs[fr.rel_path][scope_id]

    def _edge(self, source: str, target: str, kind: str, level: str | None = None,
              line: int | None = None) -> None:
        key = (source, target, kind)
        edge = self.edges.get(key)
        if edge is None:
            edge = self.edges[key] = Edge(source, target, kind, level)
        elif level is not None and (edge.confidence is None or rank(level) > rank(edge.confidence)):
            edge.confidence = level
        if line is not None and line not in edge.lines:
            edge.lines.append(line)

    def add_call(self, fr: FileResult, call: Call, res: Resolution) -> None:
        """Thêm cạnh CALLS, hoặc một `Ref` nếu lời gọi có quá nhiều ứng viên."""
        level = confidence(res)
        if level is None:
            return
        source = self._scope_node(fr, call.caller_id)
        if res.kind == RESOLVED and res.callee_id:
            targets = [res.callee_id]
        elif len(res.candidates) > MAX_AMBIGUOUS_CANDIDATES:
            candidates = sorted(self.def_node[d] for d in res.candidates)
            self.refs.append(Ref(source, call.line, call.chain[-1], res.via, candidates))
            return
        else:
            targets = res.candidates
        for def_id in targets:
            self._edge(source, self.def_node[def_id], CALLS, level, call.line)

    def mark_tests(self, fr: FileResult, index: RepoIndex) -> None:
        """Đánh dấu node là bài test. Class unittest: một lớp trong chuỗi kế thừa (tính cả
        lớp cha trong repo) có lớp cha tên kết thúc bằng `TestCase`."""
        unittest_class: dict[str, bool] = {}

        def is_unittest_class(class_id: str) -> bool:
            if class_id not in unittest_class:
                d = index.defs.get(class_id)
                unittest_class[class_id] = d is not None and d.kind == CLASS and any(
                    chain[-1].endswith(UNITTEST_BASE_SUFFIX)
                    for cls in index.mro(class_id)[0] for chain in index.defs[cls].bases)
            return unittest_class[class_id]

        for d in fr.definitions:
            node = self.nodes.get(self.def_node.get(d.id, ""))
            if node is None or d.kind not in (FUNCTION, METHOD) or index.defs.get(d.id) is not d:
                continue
            node.is_test = is_test_case(node.path, d.kind, node.qualname) or is_unittest_case(
                node.path, d.kind, node.qualname,
                d.kind == METHOD and is_unittest_class(d.parent_id))

    def add_references(self, fr: FileResult, index: RepoIndex) -> None:
        """Cạnh tới hàm/method của repo được dùng như giá trị. Class không tính (truyền class
        là chuyện thường và không nói gì về method của nó)."""
        for ref in fr.references:
            res = index.resolve_chain(ref.chain, fr, ref.scope_id)
            if res.kind != RESOLVED or res.via not in _REFERENCE_VIA or not res.callee_id:
                continue
            if index.defs[res.callee_id].kind == CLASS:
                continue
            source = self._scope_node(fr, ref.scope_id)
            target = self.def_node.get(res.callee_id)
            if target is not None and target != source:
                self._edge(source, target, REFERENCES, None, ref.line)

    def add_inherits(self, fr: FileResult, index: RepoIndex) -> None:
        """Cạnh class -> lớp cha trong repo (lớp cha ngoài repo không có node)."""
        for d in fr.definitions:
            node_id = self.def_node.get(d.id)
            if d.kind != CLASS or node_id is None or index.defs.get(d.id) is not d:
                continue
            for base in index.class_bases(d.id)[0]:
                target = self.def_node.get(base)
                if target is not None and target != node_id:
                    self._edge(node_id, target, INHERITS)

    def index_fixtures(self, files: list[FileResult]) -> None:
        """Fixture pytest theo file: {file: {tên fixture: id node}}. Tên là tên hàm; fixture
        đổi tên bằng `@pytest.fixture(name=...)` không được nhận ra."""
        for fr in files:
            for d in fr.definitions:
                node_id = self.def_node.get(d.id)
                if (node_id is not None and d.kind in (FUNCTION, METHOD)
                        and _FIXTURE_DECORATORS.intersection(d.decorators)
                        and d.parent_id == fr.module_id):
                    self.fixtures.setdefault(fr.rel_path, {}).setdefault(d.name, node_id)

    def _visible_fixture(self, rel_path: str, name: str) -> str | None:
        """Fixture `name` mà file `rel_path` nhìn thấy: trong chính file đó, rồi trong
        conftest.py của thư mục chứa nó và các thư mục cha (gần nhất thắng, như pytest)."""
        found = self.fixtures.get(rel_path, {}).get(name)
        if found is not None:
            return found
        folder = PurePosixPath(rel_path).parent
        while True:
            conftest = (folder / CONFTEST).as_posix()
            found = self.fixtures.get(conftest, {}).get(name)
            if found is not None or folder == folder.parent:
                return found
            folder = folder.parent

    def add_fixture_uses(self, fr: FileResult) -> None:
        """Hàm `test*` và fixture yêu cầu fixture khác qua tên tham số. Mức tin cậy vừa: khớp
        theo tên, không biết fixture của plugin hay fixture bị ghi đè lúc chạy."""
        if not self.fixtures:
            return
        for d in fr.definitions:
            node_id = self.def_node.get(d.id)
            if node_id is None or d.kind not in (FUNCTION, METHOD):
                continue
            is_fixture = bool(_FIXTURE_DECORATORS.intersection(d.decorators))
            if not (d.name.startswith("test") or is_fixture):
                continue
            for param in d.params:
                target = self._visible_fixture(fr.rel_path, param)
                if target is not None and target != node_id:
                    self._edge(node_id, target, USES_FIXTURE, MEDIUM, d.line)

    def add_imports(self, fr: FileResult, index: RepoIndex) -> None:
        for target in [*fr.imports.values(), *fr.star_imports]:
            for module_id, _ in index.split_module(target, fr.module_id):
                file_id = self.module_file.get(module_id)
                # Package không có __init__.py (namespace package) không có node file.
                if file_id is not None and file_id != fr.rel_path:
                    self._edge(fr.rel_path, file_id, IMPORTS)


def build_graph(repo: str, files: list[FileResult], index: RepoIndex,
                resolutions: list[tuple[FileResult, Call, Resolution]]) -> Graph:
    """`files` và `index` phải cùng thứ tự file với lúc tạo `RepoIndex`."""
    b = _Builder(repo)
    for fr in files:
        b.add_file(fr)
    kinds: Counter[str] = Counter()
    calls_by_via: Counter[str] = Counter()
    calls_by_reason: Counter[str] = Counter()
    for fr, call, res in resolutions:
        kinds[res.kind] += 1
        if res.via:
            calls_by_via[res.via] += 1
        if res.reason:
            calls_by_reason[res.reason] += 1
        b.add_call(fr, call, res)
        b.add_mcp_call(fr, call)
    b.index_fixtures(files)
    for fr in files:
        b.add_imports(fr, index)
        b.add_inherits(fr, index)
        b.add_references(fr, index)
        b.mark_tests(fr, index)
        b.add_fixture_uses(fr)

    edges = sorted(b.edges.values(), key=lambda e: (e.kind, e.source, e.target))
    for e in edges:
        e.lines.sort()
    nodes = sorted(b.nodes.values(), key=lambda n: n.id)
    call_edges = [e for e in edges if e.kind == CALLS]
    stats: dict[str, Any] = {
        "pipeline_version": PIPELINE_VERSION,
        "python_files": len(files),
        "parse_error_files": [f.rel_path for f in files if f.has_error],
        "nodes": dict(Counter(n.kind for n in nodes)),
        "tests": sum(1 for n in nodes if n.is_test),
        "calls": {k: kinds.get(k, 0) for k in KINDS},
        "calls_by_via": dict(sorted(calls_by_via.items())),
        "calls_by_reason": dict(sorted(calls_by_reason.items())),
        "refs": len(b.refs),
        "max_ambiguous_candidates": MAX_AMBIGUOUS_CANDIDATES,
        "edges": {CALLS: 0, IMPORTS: 0} | dict(Counter(e.kind for e in edges)),
        "call_edges_by_confidence": dict(Counter(e.confidence for e in call_edges)),
    }
    refs = sorted(b.refs, key=lambda r: (r.source, r.line, r.name))
    return Graph(repo, nodes, edges, refs, stats)
