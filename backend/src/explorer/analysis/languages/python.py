"""Python: parse bằng `parsing/python`, resolve bằng `resolve/call_resolver.py`, rồi thêm node,
cạnh CALLS/IMPORTS/INHERITS/REFERENCES, cạnh MCP, fixture pytest và đánh dấu test.

Logic chuyển nguyên từ `graph.py` cũ (trước khi tách đa ngôn ngữ), không đổi hành vi.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath

from ..graph import (
    CALLS,
    DISPATCHES,
    IMPORTS,
    INHERITS,
    MAX_AMBIGUOUS_CANDIDATES,
    MCP_CALLS,
    PYTHON,
    REFERENCES,
    USES_FIXTURE,
    GraphBuilder,
    Node,
    Ref,
    def_node_id,
)
from ..kinds import CLASS, FUNCTION, METHOD
from ..parsing.python import Call, FileResult, extract, new_parser
from ..parsing.python.mcp import CLIENT_METHODS as MCP_CLIENT_METHODS
from ..parsing.python.mcp import RESOURCE, uri_matches
from ..resolve import HIGH, MEDIUM, RESOLVED, RepoIndex, Resolution, confidence, resolve_all
from ..test_detection import (
    UNITTEST_BASE_SUFFIX,
    is_test_case,
    is_unittest_case,
    is_unittest_file,
)
from .base import SourceText

# Chỉ nhận tham chiếu tìm được qua phạm vi, import hoặc `self.m` (method của chính class,
# ví dụ `callback=self.on_done`); không đoán theo tên toàn repo.
_REFERENCE_VIA = frozenset({"scope", "import", "star_import", "self"})
_TEST_DIRS = frozenset({"tests", "test"})
_FIXTURE_DECORATORS = frozenset({
    "pytest.fixture", "fixture", "pytest_asyncio.fixture", "pytest.yield_fixture"})
CONFTEST = "conftest.py"


def _short(decorator: str) -> str:
    return decorator.rsplit(".", 1)[-1]


def _starts_chain(decorators: list[str]) -> bool:
    """Bản đầu của một hàm có thể được định nghĩa tiếp: `@property`, `@overload`."""
    return any(_short(d) in ("property", "cached_property", "overload") for d in decorators)


def _continues_chain(decorators: list[str]) -> bool:
    """Bản định nghĩa lại là phần tiếp của cùng một hàm: setter/deleter của property,
    `@overload` khác, hoặc thân thật (không decorator) sau chuỗi `@overload`."""
    return not decorators or any(
        _short(d) in ("setter", "deleter", "getter", "overload") for d in decorators)


class PythonLanguage:
    name = PYTHON
    extensions = frozenset({".py"})
    skip_dirs: frozenset[str] = frozenset()

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        parser = new_parser()
        # tree-sitter làm việc trên byte nên file không phải UTF-8 vẫn parse được.
        files = [extract(parser.parse(s.data), s.rel_path, s.data) for s in sources]
        index, resolutions = resolve_all(files)
        add_python_graph(builder, files, index, resolutions)


def add_python_graph(b: GraphBuilder, files: list[FileResult], index: RepoIndex,
                     resolutions: list[tuple[FileResult, Call, Resolution]]) -> None:
    """`files` và `index` phải cùng thứ tự file với lúc tạo `RepoIndex`."""
    p = _PythonGraph(b)
    for fr in files:
        p.add_file(fr)
    for fr, call, res in resolutions:
        b.count_resolution(res)
        p.add_call(fr, call, res)
        p.add_mcp_call(fr, call)
    p.index_fixtures(files)
    for fr in files:
        p.add_imports(fr, index)
        p.add_inherits(fr, index)
        p.add_references(fr, index)
        p.mark_tests(fr, index)
        p.add_fixture_uses(fr)


class _PythonGraph:
    def __init__(self, b: GraphBuilder) -> None:
        self.b = b
        self.module_file: dict[str, str] = {}  # module_id -> id node file
        self.fixtures: dict[str, dict[str, str]] = {}  # xem index_fixtures
        self.def_node: dict[str, str] = {}  # id định nghĩa toàn repo -> id node
        self.local_defs: dict[str, dict[str, str]] = {}  # rel_path -> {id định nghĩa: id node}
        self.mcp_handled: dict[str, set[str]] = {}  # loại MCP -> khóa có hàm xử lý trong repo

    def add_file(self, fr: FileResult) -> None:
        self.b.add_file(fr.rel_path, fr.lines, fr.has_error, PYTHON)
        # Giống RepoIndex: hai file cùng module_id (a.py và a/__init__.py) thì giữ file đầu.
        self.module_file.setdefault(fr.module_id, fr.rel_path)
        local = self.local_defs.setdefault(fr.rel_path, {})
        prefix = len(fr.module_id) + 1
        # Định nghĩa lại cùng tên trong cùng phạm vi (`@property` + setter, `@overload` + thân
        # thật) là một node: giữ thông tin của bản đầu, nhưng khoảng dòng phủ mọi bản để đoạn
        # code hiển thị và hash thân hàm gồm cả setter và thân thật.
        last_end: dict[str, int] = {}
        chain: dict[str, bool] = {}  # bản đầu là property hoặc @overload
        for d in fr.definitions:
            if d.id not in last_end:
                last_end[d.id] = d.end_line
                chain[d.id] = _starts_chain(d.decorators)
            elif chain[d.id] and _continues_chain(d.decorators):
                last_end[d.id] = max(last_end[d.id], d.end_line)
        for d in fr.definitions:
            if d.id in local:
                continue
            qualname = d.id[prefix:]
            node_id = def_node_id(fr.rel_path, qualname)
            parent_id = fr.rel_path if d.parent_id == fr.module_id else local[d.parent_id]
            self.b.add_node(Node(node_id, d.kind, d.name, fr.rel_path, parent_id,
                                 qualname=qualname, line=d.line, end_line=last_end[d.id],
                                 decorators=list(d.decorators)))
            local[d.id] = node_id
            self.def_node.setdefault(d.id, node_id)
            if d.mcp_handler is not None:
                # Server MCP gọi hàm khi nhận lời gọi tới khóa này: chắc chắn theo decorator.
                h = d.mcp_handler
                self.mcp_handled.setdefault(h.kind, set()).add(h.key)
                self.b.edge(self.b.mcp(h.kind, h.key), node_id, DISPATCHES, HIGH)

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
            self.b.edge(source, self.b.mcp(kind, key), MCP_CALLS, MEDIUM, call.line)

    def _scope_node(self, fr: FileResult, scope_id: str) -> str:
        if scope_id == fr.module_id:
            return fr.rel_path
        return self.local_defs[fr.rel_path][scope_id]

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
            self.b.add_ref(Ref(source, call.line, call.chain[-1], res.via, candidates))
            return
        else:
            targets = res.candidates
        for def_id in targets:
            self.b.edge(source, self.def_node[def_id], CALLS, level, call.line)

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
            node = self.b.nodes.get(self.def_node.get(d.id, ""))
            if node is None or d.kind not in (FUNCTION, METHOD) or index.defs.get(d.id) is not d:
                continue
            node.is_test = is_test_case(node.path, d.kind, node.qualname) or is_unittest_case(
                node.path, d.kind, node.qualname,
                d.kind == METHOD and is_unittest_class(d.parent_id))

    def add_references(self, fr: FileResult, index: RepoIndex) -> None:
        """Cạnh tới hàm/method của repo được dùng như giá trị. Class không tính (truyền class
        là chuyện thường và không nói gì về method của nó)."""
        for ref in fr.references:
            res = (index.resolve_self_attribute(ref.chain, ref.scope_id)
                   or index.resolve_chain(ref.chain, fr, ref.scope_id))
            if res.kind != RESOLVED or res.via not in _REFERENCE_VIA or not res.callee_id:
                continue
            if index.defs[res.callee_id].kind == CLASS:
                continue
            source = self._scope_node(fr, ref.scope_id)
            target = self.def_node.get(res.callee_id)
            if target is not None and target != source:
                self.b.edge(source, target, REFERENCES, None, ref.line)

    def add_inherits(self, fr: FileResult, index: RepoIndex) -> None:
        """Cạnh class -> lớp cha trong repo (lớp cha ngoài repo không có node)."""
        for d in fr.definitions:
            node_id = self.def_node.get(d.id)
            if d.kind != CLASS or node_id is None or index.defs.get(d.id) is not d:
                continue
            for base in index.class_bases(d.id)[0]:
                target = self.def_node.get(base)
                if target is not None and target != node_id:
                    self.b.edge(node_id, target, INHERITS)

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
            # Hàm `test*` chỉ nhận fixture khi nằm trong file test hoặc thư mục `tests`/`test`:
            # pytest không thu thập `app/svc.py::test_connection`, nên tham số `db` của nó không
            # phải fixture. File test đặt tên khác (`tests/perf/micro.py`, chạy bằng
            # `pytest <đường dẫn>`) vẫn được nhận nhờ điều kiện thư mục.
            is_test = d.name.startswith("test") and (
                is_unittest_file(fr.rel_path)
                or not _TEST_DIRS.isdisjoint(fr.rel_path.split("/")[:-1]))
            if not (is_test or is_fixture):
                continue
            for param in d.params:
                target = self._visible_fixture(fr.rel_path, param)
                if target is not None and target != node_id:
                    self.b.edge(node_id, target, USES_FIXTURE, MEDIUM, d.line)

    def add_imports(self, fr: FileResult, index: RepoIndex) -> None:
        scoped = [t for names in fr.scoped_imports.values() for t in names.values()]
        for target in [*fr.imports.values(), *scoped, *fr.star_imports,
                       *fr.imported_modules]:
            for module_id, _ in index.split_module(target, fr.module_id):
                file_id = self.module_file.get(module_id)
                # Package không có __init__.py (namespace package) không có node file.
                if file_id is not None and file_id != fr.rel_path:
                    self.b.edge(fr.rel_path, file_id, IMPORTS)
