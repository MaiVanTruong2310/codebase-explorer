"""So sánh hai đồ thị (analysis/compare.py) và hai commit git thật (worker/commit_compare.py)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from explorer.analysis import analyze
from explorer.analysis.compare import (
    MAX_CHANGED,
    MAX_DEPTH,
    MAX_IMPACTED,
    compare,
    diff_nodes,
    empty_comparison,
    impacted_by,
    nodes_in_ranges,
    parse_unified_diff,
)
from explorer.analysis.graph import Graph
from explorer.worker.commit_compare import (
    CompareError,
    compare_local,
    export_local,
    resolve_local,
)
from explorer.worker.compare_guard import CompareBusyError, CompareGuard

BASE = {
    "app/__init__.py": "",
    "app/core.py": "LIMIT = 1\n\n\ndef f():\n    return 1\n\n\ndef unused():\n    return 0\n",
    "app/svc.py": "from .core import f\n\n\ndef g():\n    return f()\n",
    "app/api.py": "from .svc import g\n\n\ndef h():\n    return g()\n",
    "tests/test_api.py": "from app.api import h\n\n\ndef test_h():\n    assert h() == 1\n",
}


def graph_of(root: Path, files: dict[str, str]) -> Graph:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return analyze(root, "demo")


@pytest.fixture()
def base_graph(tmp_path: Path) -> Graph:
    return graph_of(tmp_path / "base", BASE)


def head_of(tmp_path: Path, **changes: str | None) -> Graph:
    """Đồ thị của BASE sau khi áp `changes` (khoá dùng `__` thay `/`; None là xoá file)."""
    files = dict(BASE)
    for key, text in changes.items():
        rel = key.replace("__", "/").replace("_py", ".py")
        if text is None:
            files.pop(rel, None)
        else:
            files[rel] = text
    return graph_of(tmp_path / "head", files)


def ids(rows: list, change: str | None = None) -> list[str]:
    return [r.node_id for r in rows if change is None or r.change == change]


def test_modified_function_impacts_callers_and_tests(tmp_path: Path, base_graph: Graph) -> None:
    head = head_of(tmp_path, app__core_py=BASE["app/core.py"].replace("return 1", "return 2"))
    result = compare(base_graph, head)
    assert ids(result.changed, "modified") == ["app/core.py", "app/core.py::f"]
    assert ids(result.changed, "added") == [] and ids(result.changed, "removed") == []
    by_id = {i.node_id: i.distance for i in result.impacted}
    assert by_id == {"app/svc.py::g": 1, "app/api.py::h": 2, "tests/test_api.py::test_h": 3}
    assert result.counts["impacted_tests"] == 1 and not result.truncated
    # Hàm không liên quan không bị tính, và gốc không tự là "bị ảnh hưởng".
    assert "app/core.py::unused" not in by_id and "app/core.py::f" not in by_id


def test_removed_function_keeps_surviving_callers(tmp_path: Path, base_graph: Graph) -> None:
    head = head_of(tmp_path, app__core_py="LIMIT = 1\n")
    result = compare(base_graph, head)
    removed = ids(result.changed, "removed")
    assert "app/core.py::f" in removed and "app/core.py::unused" in removed
    by_id = {i.node_id: i.distance for i in result.impacted}
    # `g` vẫn còn ở bản mới và từng gọi `f`: có thể đã hỏng.
    assert by_id["app/svc.py::g"] == 1 and by_id["app/api.py::h"] == 2


def test_removed_caller_is_not_reported(tmp_path: Path, base_graph: Graph) -> None:
    head = head_of(tmp_path, app__core_py="LIMIT = 1\n", app__svc_py=None, app__api_py=None,
                   tests__test_api_py=None)
    result = compare(base_graph, head)
    assert result.impacted == []  # mọi nơi gọi tới `f` cũng đã bị xoá


def test_added_function_is_not_a_seed(tmp_path: Path, base_graph: Graph) -> None:
    extra = "\n\ndef fresh():\n    return f()\n"
    head = head_of(tmp_path, app__core_py=BASE["app/core.py"] + extra)
    result = compare(base_graph, head)
    assert ids(result.changed, "added") == ["app/core.py::fresh"]
    assert result.impacted == []


def test_module_level_change_is_counted_not_propagated(tmp_path: Path,
                                                        base_graph: Graph) -> None:
    head = head_of(tmp_path, app__core_py=BASE["app/core.py"].replace("LIMIT = 1", "LIMIT = 9"))
    result = compare(base_graph, head)
    assert ids(result.changed) == ["app/core.py"]
    assert result.counts["module_level_files"] == 1 and result.impacted == []


def test_identical_graphs_have_no_changes(tmp_path: Path, base_graph: Graph) -> None:
    result = compare(base_graph, graph_of(tmp_path / "again", BASE))
    assert result.changed == [] and result.impacted == []
    assert result.counts["modified"] == 0


def test_depth_limits_the_walk(tmp_path: Path, base_graph: Graph) -> None:
    head = head_of(tmp_path, app__core_py=BASE["app/core.py"].replace("return 1", "return 2"))
    assert [i.node_id for i in compare(base_graph, head, depth=1).impacted] == [
        "app/svc.py::g"]
    with pytest.raises(ValueError):
        compare(base_graph, head, depth=0)
    with pytest.raises(ValueError):
        compare(base_graph, head, depth=MAX_DEPTH + 1)


def test_impacted_by_excludes_seeds(base_graph: Graph) -> None:
    reach = impacted_by(base_graph, ["app/core.py::f"], depth=2)
    assert reach == {"app/svc.py::g": 1, "app/api.py::h": 2}


def test_diff_nodes_ignores_directories(tmp_path: Path, base_graph: Graph) -> None:
    head = head_of(tmp_path, app__new_py="def n():\n    return 1\n")
    assert ids(diff_nodes(base_graph, head)) == ["app/new.py", "app/new.py::n"]


# ---- xem trước khi push: khoảng dòng ------------------------------------------------------

DIFF = """\
diff --git a/app/core.py b/app/core.py
--- a/app/core.py
+++ b/app/core.py
@@ -5 +5 @@ def f():
-    return 1
+    return 2
@@ -8,0 +9,2 @@
+# thêm
+# thêm
diff --git a/app/new.py b/app/new.py
--- /dev/null
+++ b/app/new.py
@@ -0,0 +1,2 @@
+x = 1
+y = 2
"""


def test_parse_unified_diff_uses_old_side_and_skips_new_files() -> None:
    assert parse_unified_diff(DIFF) == {"app/core.py": [(5, 5), (8, 9)]}


def test_nodes_in_ranges_picks_innermost_definition(tmp_path: Path) -> None:
    graph = graph_of(tmp_path, {
        "m.py": "class K:\n    def a(self):\n        return 1\n\n    def b(self):\n"
                "        return 2\n"})
    assert nodes_in_ranges(graph, {"m.py": [(3, 3)]}) == ["m.py::K.a"]
    assert nodes_in_ranges(graph, {"m.py": [(1, 1)]}) == ["m.py::K"]
    assert nodes_in_ranges(graph, {"other.py": [(1, 9)]}) == []


# ---- git thật -----------------------------------------------------------------------------

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="không có git")


def run_git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo), *args],
                   check=True, capture_output=True)


@needs_git
def test_compare_local_commits(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    graph_of(repo, BASE)
    run_git(repo, "init", "-q")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "gốc")
    (repo / "app/core.py").write_text(BASE["app/core.py"].replace("return 1", "return 2"),
                                      encoding="utf-8")
    run_git(repo, "commit", "-q", "-am", "sửa f")

    base_sha, head_sha, result = compare_local(repo, "HEAD~1", "HEAD")
    assert base_sha != head_sha and len(base_sha) == 40
    assert ids(result.changed, "modified") == ["app/core.py", "app/core.py::f"]
    assert [i.node_id for i in result.impacted][:2] == ["app/svc.py::g", "app/api.py::h"]


@needs_git
def test_resolve_local_rejects_bad_input(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(repo, "init", "-q")
    with pytest.raises(CompareError):
        resolve_local(repo, "--output=/tmp/x")
    with pytest.raises(CompareError):
        resolve_local(repo, "khong-ton-tai")


def test_impacted_tests_counted_beyond_the_listing_cap(tmp_path: Path) -> None:
    """Bài test nằm xa nhất nên bị cắt khỏi danh sách đầu tiên, nhưng vẫn phải được đếm."""
    callers = "".join(f"def c{i}():\n    return core()\n\n\n" for i in range(MAX_IMPACTED + 20))
    files = {
        "app/core.py": "def core():\n    return 1\n",
        "app/many.py": "from .core import core\n\n\n" + callers,
        "tests/test_many.py": "from app.many import c0\n\n\ndef test_c0():\n    assert c0() == 1\n",
    }
    base = graph_of(tmp_path / "b", files)
    files["app/core.py"] = "def core():\n    return 2\n"
    result = compare(base, graph_of(tmp_path / "h", files))
    assert result.truncated and len(result.impacted) == MAX_IMPACTED
    assert result.counts["impacted"] > MAX_IMPACTED
    assert result.counts["impacted_tests"] == 1


def test_file_with_only_an_added_function_is_not_module_level(
        tmp_path: Path, base_graph: Graph) -> None:
    extra = "\n\ndef extra():\n    return 3\n"
    added = head_of(tmp_path, app__core_py=BASE["app/core.py"] + extra)
    assert compare(base_graph, added).counts["module_level_files"] == 0


def test_changed_list_is_capped_but_counts_are_not(tmp_path: Path) -> None:
    n = MAX_CHANGED + 10
    base = graph_of(tmp_path / "b", {"a.py": "def keep():\n    return 0\n"})
    body = "".join(f"def n{i}():\n    return {i}\n\n\n" for i in range(n))
    head = graph_of(tmp_path / "h", {"a.py": "def keep():\n    return 0\n\n\n" + body})
    result = compare(base, head)
    assert result.changed_truncated and len(result.changed) == MAX_CHANGED
    assert result.counts["added"] == n
    assert all(c.kind != "file" for c in result.changed)  # hàm được giữ trước file


def test_empty_comparison_has_all_counts() -> None:
    r = empty_comparison(3)
    assert r.depth == 3 and r.changed == [] and set(r.counts) >= {"added", "impacted_tests"}


def test_parse_unified_diff_ignores_removed_lines_that_look_like_headers() -> None:
    diff = (
        "--- a/db/schema.sql\n+++ b/db/schema.sql\n@@ -3,2 +3,1 @@\n"
        "--- ghi chú SQL bị xoá\n-DROP TABLE x;\n+SELECT 1;\n"
        "@@ -20 +19 @@\n-old\n+new\n"
        "--- a/app/core.py\n+++ b/app/core.py\n@@ -1 +1 @@\n-a\n+b\n"
    )
    assert parse_unified_diff(diff) == {"db/schema.sql": [(3, 4), (20, 20)],
                                         "app/core.py": [(1, 1)]}


def test_export_local_rejects_non_sha(tmp_path: Path) -> None:
    with pytest.raises(CompareError):
        export_local(tmp_path, "--exec=calc", tmp_path)


def test_compare_guard_limits_per_tenant_and_globally() -> None:
    guard = CompareGuard(slots=2, per_tenant=1)
    with guard.slot("a"):
        with pytest.raises(CompareBusyError), guard.slot("a"):
            pass
        # Hết 2 slot toàn máy chủ.
        with guard.slot("b"), pytest.raises(CompareBusyError), guard.slot("c"):
            pass
    with guard.slot("a"):  # đã nhả
        pass


def test_compare_guard_cache_expires_and_is_bounded() -> None:
    guard = CompareGuard(ttl=0.05, max_items=2)
    for i in range(3):
        guard.put(i, {"v": i})
    assert guard.get(0) is None and guard.get(2) == {"v": 2}
    time.sleep(0.08)
    assert guard.get(2) is None


def test_compare_guard_single_flight_runs_once() -> None:
    guard = CompareGuard()
    runs: list[int] = []

    def work() -> None:
        with guard.single_flight("k"):
            if guard.get("k") is None:
                runs.append(1)
                time.sleep(0.1)
                guard.put("k", {})

    threads = [threading.Thread(target=work) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert runs == [1]


def test_compare_github_same_sha_does_not_download() -> None:
    from explorer.worker.commit_compare import compare_github

    sha = "c" * 40
    # URL không hợp lệ: nếu có tải thì ném lỗi; trùng SHA phải trả kết quả rỗng ngay.
    result = compare_github("not-a-url", sha, sha)
    assert result.changed == [] and result.counts["impacted"] == 0
