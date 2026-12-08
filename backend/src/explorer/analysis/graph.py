"""Đồ thị của một repo: node (thư mục, file, class, hàm, method), cạnh CALLS, IMPORTS
và ref (lời gọi có quá nhiều ứng viên để vẽ thành cạnh).

ID node ổn định, dựa trên đường dẫn và tên đầy đủ theo phạm vi, không chứa số dòng:
- thư mục: đường dẫn tương đối (`pkg/sub`), gốc repo là `.`;
- file: đường dẫn tương đối (`pkg/sub/mod.py`);
- class, hàm, method: `<file>::<tên trong file>` (`pkg/sub/mod.py::Foo.bar`);
- tool, resource, prompt MCP (node ảo, không nằm trong cây thư mục): `mcp:<loại>:<khóa>`, ví
  dụ `mcp:tool:get_weather`, `mcp:resource:server://info`.

Quan hệ chứa (thư mục > file > class > method) nằm ở `Node.parent`, không thành cạnh.

`GraphBuilder` không biết gì về ngôn ngữ: mỗi ngôn ngữ (`analysis/languages/`) tự parse,
tự resolve rồi thêm node, cạnh và ref của mình vào builder. Ngôn ngữ này không nhìn thấy định
nghĩa của ngôn ngữ khác, nên không có cạnh xuyên ngôn ngữ.

Lời gọi MCP (`session.call_tool("x")`, `read_resource("uri")`, `get_prompt("x")`) đi qua giao
thức, không phải lời gọi Python. Đồ thị nối qua node MCP: nơi gọi -MCP_CALLS-> `mcp:tool:x`
-DISPATCHES-> hàm `@mcp.tool()` tên "x". Chiều cạnh theo luồng gọi, nên đồ thị gọi và impact đi
xuyên qua node MCP như một lời gọi thường. Xem `parsing/python/mcp.py`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from .resolve import KINDS, Resolution
from .resolve.confidence import rank

if TYPE_CHECKING:
    from .parsing.python import Call, FileResult
    from .resolve import RepoIndex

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
# Method -> method cùng chữ ký của lớp cha hoặc interface trong repo mà nó ghi đè (Java).
# Không phải lời gọi nên không nằm trong CALL_KINDS. `impact` và `trace` dùng cạnh này để đi
# qua lời gọi tới interface (`repo.save()` có thể chạy `RepoImpl.save`), xem plan đa ngôn ngữ,
# quyết định D3.
OVERRIDES = "OVERRIDES"
# Nơi dùng -> hàm của repo được nhắc tới mà không gọi (callback, `Depends(f)`, `return f`,
# `{"k": f}`, `@deco`). Python và TS/JS; Java chỉ ở `Foo::bar`, `Foo::new`.
# Không phải lời gọi nên không nằm trong CALL_KINDS; cho biết hàm có được dùng.
REFERENCES = "REFERENCES"
# Các loại cạnh "gọi" mà đồ thị gọi và impact đi theo.
CALL_KINDS = (CALLS, MCP_CALLS, DISPATCHES, USES_FIXTURE)
# Tăng khi thay đổi làm đồ thị của cùng một mã nguồn khác đi; lưu theo từng lần quét.
# 4: thêm Java (node, cạnh OVERRIDES). Đồ thị của mã nguồn Python không đổi so với 3.
# 5: Java giữ tham số generic (thêm cạnh qua `List<T>.get`, Optional...), `Foo::new`.
# 6: thêm `body_hash` cho file/class/hàm/method (fingerprint.py); node và cạnh không đổi.
# 7: thêm TypeScript/JavaScript (file, node, cạnh mới). Đồ thị Python và Java không đổi.
# 8: TS/JS suy kiểu receiver, gọi qua interface, REFERENCES, điểm vào Next.js (decorator giả
#    `next:*`). Đồ thị Python và Java không đổi.
# 9: TS/JS giai đoạn 3: node cho hàm bọc, object literal, CommonJS, `X.prototype.m`; workspace
#    `package.json` và decorator giả `package:export`; OVERRIDES; sửa lời gọi generic sau
#    `await`. Đồ thị Python và Java không đổi.
# 10: Python và TS/JS: REFERENCES cho mọi lần nhắc tới hàm mà không gọi (giá trị trong dict,
#     object literal, list, phép gán, nhánh `a if c else f`, decorator...), thay cho danh sách
#     vị trí cố định (đối số, `return`, thuộc tính JSX). Python nhận thêm `self.m` làm giá trị.
#     Đồ thị Java không đổi.
# 11: Sửa lỗi P0 của đợt kiểm toán: TS `namespace Foo` gộp với `function/class Foo` thành node
#     của hàm/class; Python hết RecursionError (field gán từ chuỗi gọi, vòng star import) và
#     thứ tự package tất định; bỏ cạnh/ref trỏ tới node không tồn tại (`dangling_dropped`).
# 12: Sửa lỗi P1 (cạnh sai): Python import trong hàm không che import cấp file; Java method
#     private không OVERRIDES, `T...` cùng chữ ký `T[]`, khai báo mảng kiểu C (`String x[]`);
#     TS `before()`/`after()` không đối số hoặc trong bài test không phải hook,
#     `beforeEach(fn)` và `it.each(getCases())` có lời gọi.
# 13: Sửa lỗi P2 (mất cạnh): TS receiver trong ngoặc, `namespace A.B`, `paths` bắt mọi tên
#     quay về package/npm; Java field tĩnh và hằng enum làm receiver; Python lớp cha generic
#     (`Base[T]`), IMPORTS cho `import a.b.c`; thư mục bỏ qua theo ngôn ngữ lọc ngay khi duyệt.
# 14: Sửa lỗi Medium: Python annotation khi vế phải không rõ kiểu, `**kwargs`/biến
#     comprehension/tham số lambda là biến cục bộ, fixture chỉ cho test trong file test,
#     `Outer.inner.run()`; Java comment trong extends, biến khối `static {}`, accessor record,
#     IMPORTS của `import static X.*`; TS không tự kế thừa, cài đặt qua interface con,
#     `export default memo(...)`, `extends` mảng, REFERENCES trong bảng route; hash tách dòng
#     như tree-sitter.
#   18: thêm họ ngôn ngữ C# (`.cs`); resolver Java tham số hoá bằng `Platform` (đồ thị Java
#     không đổi).
#   20: C# file có nhiều namespace trùng qualname không còn lẫn metadata (override, local
#     function, cài đặt tường minh...) giữa các namespace; dòng `#if` nằm trong chuỗi
#     `@$"..."` nhiều dòng không còn bị coi là chỉ thị tiền xử lý.
#   21: thêm họ ngôn ngữ Go (`.go`, `go.mod`). Đồ thị Python, Java, TS/JS, C# không đổi.
#   22: Go giai đoạn 2: OVERRIDES từ method cài đặt tới method của interface, REFERENCES, kiểu
#     trả về của hàm generic thư viện chuẩn, `go:generated`, bản theo hệ điều hành của file gọi.
#     Đồ thị các ngôn ngữ khác không đổi.
#   23: Go: gọi hàm generic có đối số kiểu (`F[int]()`), đọc `//go:build` khi chọn bản theo hệ
#     điều hành, thành viên lấy qua field nhúng ngoài repo là external. Chỉ đổi đồ thị Go.
PIPELINE_VERSION = "23"

PYTHON = "python"
JAVA = "java"
TYPESCRIPT = "typescript"  # .ts .tsx .mts .cts
JAVASCRIPT = "javascript"  # .js .jsx .mjs .cjs; cùng họ ngôn ngữ với TYPESCRIPT
CSHARP = "csharp"  # .cs
GO = "go"  # .go


def mcp_node_id(kind: str, key: str) -> str:
    return f"mcp:{kind}:{key}"

# Lời gọi ambiguous có nhiều ứng viên hơn ngưỡng này không tạo cạnh mà thành `Ref`:
# `obj.get()` khớp hàng chục method `get` sẽ làm nhiễu đồ thị và impact.
MAX_AMBIGUOUS_CANDIDATES = 5


@dataclass(slots=True)
class Node:
    id: str
    # DIRECTORY | FILE | CLASS | FUNCTION | METHOD | MCP. Interface, enum, record, annotation
    # của Java là CLASS; constructor là METHOD tên `<init>`.
    kind: str
    name: str
    path: str  # thư mục hoặc file chứa node, tương đối với gốc repo
    parent: str | None  # None với gốc repo
    qualname: str | None = None  # tên trong file, chỉ với class/hàm/method
    line: int | None = None
    end_line: int | None = None
    has_error: bool = False  # chỉ với file: tree-sitter gặp lỗi cú pháp
    decorators: list[str] = field(default_factory=list)  # chỉ với class/hàm/method
    is_test: bool = False  # bài test, xem test_detection
    # Hash thân node (file, class, hàm, method), xem fingerprint.py; None với node khác.
    body_hash: str | None = None


@dataclass(slots=True)
class Edge:
    source: str
    target: str
    # CALLS | IMPORTS | MCP_CALLS | DISPATCHES | USES_FIXTURE | INHERITS | OVERRIDES | REFERENCES
    kind: str
    confidence: str | None = None  # high | medium | low; None với IMPORTS, INHERITS, OVERRIDES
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


class GraphBuilder:
    """Gom node, cạnh, ref và số đếm của mọi ngôn ngữ thành một `Graph`."""

    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.nodes: dict[str, Node] = {ROOT_ID: Node(ROOT_ID, DIRECTORY, repo, "", None)}
        self.edges: dict[tuple[str, str, str], Edge] = {}
        self.refs: list[Ref] = []
        self.files_by_language: Counter[str] = Counter()
        self.parse_error_files: list[str] = []
        self._call_kinds: Counter[str] = Counter()
        self._calls_by_via: Counter[str] = Counter()
        self._calls_by_reason: Counter[str] = Counter()

    def directory(self, path: PurePosixPath) -> str:
        if str(path) in ("", "."):
            return ROOT_ID
        node_id = path.as_posix()
        if node_id not in self.nodes:
            parent = self.directory(path.parent)
            self.nodes[node_id] = Node(node_id, DIRECTORY, path.name, node_id, parent)
        return node_id

    def add_file(self, rel_path: str, lines: int, has_error: bool, language: str) -> str:
        rel = PurePosixPath(rel_path)
        parent = self.directory(rel.parent)
        self.nodes[rel_path] = Node(rel_path, FILE, rel.name, rel_path, parent,
                                    line=1, end_line=lines, has_error=has_error)
        self.files_by_language[language] += 1
        if has_error:
            self.parse_error_files.append(rel_path)
        return rel_path

    def add_node(self, node: Node) -> str:
        self.nodes[node.id] = node
        return node.id

    def mcp(self, kind: str, key: str) -> str:
        node_id = mcp_node_id(kind, key)
        if node_id not in self.nodes:
            self.nodes[node_id] = Node(node_id, MCP, key, "", None)
        return node_id

    def edge(self, source: str, target: str, kind: str, level: str | None = None,
             line: int | None = None) -> None:
        """Thêm cạnh hoặc gộp vào cạnh đã có: giữ mức tin cậy cao nhất và mọi dòng gọi."""
        key = (source, target, kind)
        edge = self.edges.get(key)
        if edge is None:
            edge = self.edges[key] = Edge(source, target, kind, level)
        elif level is not None and (edge.confidence is None or rank(level) > rank(edge.confidence)):
            edge.confidence = level
        if line is not None and line not in edge.lines:
            edge.lines.append(line)

    def add_ref(self, ref: Ref) -> None:
        self.refs.append(ref)

    def count_resolution(self, res: Resolution) -> None:
        """Đếm lời gọi theo kind, via và reason cho phần thống kê."""
        self._call_kinds[res.kind] += 1
        if res.via:
            self._calls_by_via[res.via] += 1
        if res.reason:
            self._calls_by_reason[res.reason] += 1

    def _drop_dangling(self) -> dict[str, int]:
        """Lớp phòng thủ: bỏ cạnh và ref trỏ tới node không tồn tại, gắn node có cha không tồn
        tại vào file chứa nó. Bảng `edges` và `refs` có khoá ngoại tới `nodes`, nên một cạnh
        như vậy (do lỗi parse hoặc resolve của một file) làm hỏng cả lần ghi đồ thị. Số đã bỏ
        được trả về để ghi vào stats, không giấu lỗi."""
        ids = self.nodes.keys()
        edges = [k for k, e in self.edges.items() if e.source not in ids or e.target not in ids]
        for k in edges:
            del self.edges[k]
        kept: list[Ref] = []
        for r in self.refs:
            r.candidates = [c for c in r.candidates if c in ids]
            if r.source in ids and r.candidates:
                kept.append(r)
        refs = len(self.refs) - len(kept)
        self.refs = kept
        parents = 0
        for n in self.nodes.values():
            if n.parent is not None and n.parent not in ids:
                n.parent = n.path if n.path in ids and n.path != n.id else ROOT_ID
                parents += 1
        return {"edges": len(edges), "refs": refs, "node_parents": parents}

    def build(self) -> Graph:
        dangling = self._drop_dangling()
        edges = sorted(self.edges.values(), key=lambda e: (e.kind, e.source, e.target))
        for e in edges:
            e.lines.sort()
        nodes = sorted(self.nodes.values(), key=lambda n: n.id)
        call_edges = [e for e in edges if e.kind == CALLS]
        stats: dict[str, Any] = {
            "pipeline_version": PIPELINE_VERSION,
            # Giữ khóa cũ cho API và frontend; số file theo từng ngôn ngữ nằm ở khóa sau.
            "python_files": self.files_by_language.get(PYTHON, 0),
            "files_by_language": dict(sorted(self.files_by_language.items())),
            "parse_error_files": list(self.parse_error_files),
            "nodes": dict(Counter(n.kind for n in nodes)),
            "tests": sum(1 for n in nodes if n.is_test),
            "calls": {k: self._call_kinds.get(k, 0) for k in KINDS},
            "calls_by_via": dict(sorted(self._calls_by_via.items())),
            "calls_by_reason": dict(sorted(self._calls_by_reason.items())),
            "refs": len(self.refs),
            "max_ambiguous_candidates": MAX_AMBIGUOUS_CANDIDATES,
            "edges": {CALLS: 0, IMPORTS: 0} | dict(Counter(e.kind for e in edges)),
            "call_edges_by_confidence": dict(Counter(e.confidence for e in call_edges)),
            # Khác 0 là dấu hiệu lỗi của bộ phân tích, cần tìm nguyên nhân (xem _drop_dangling).
            "dangling_dropped": dangling,
        }
        refs = sorted(self.refs, key=lambda r: (r.source, r.line, r.name))
        return Graph(self.repo, nodes, edges, refs, stats)


def build_graph(repo: str, files: list[FileResult], index: RepoIndex,
                resolutions: list[tuple[FileResult, Call, Resolution]]) -> Graph:
    """Đồ thị của một repo chỉ có Python, từ kết quả parse và resolve đã có.

    `files` và `index` phải cùng thứ tự file với lúc tạo `RepoIndex`.
    """
    from .languages.python import add_python_graph  # tránh import vòng

    b = GraphBuilder(repo)
    add_python_graph(b, files, index, resolutions)
    return b.build()
