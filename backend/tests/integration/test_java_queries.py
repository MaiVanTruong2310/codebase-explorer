"""Truy vấn trên repo Java: impact, tests_for và trace đi qua cạnh OVERRIDES; dead_code với
constructor và @Override; API nhận tham số follow_overrides.

Giá trị mong đợi suy ra từ mã nguồn của repo mẫu (FILES), không chép từ kết quả chạy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.store.db import make_session_factory
from explorer.store.queries import FileChange, changes, dead_code, impact, trace
from explorer.store.queries import tests_for as linked_tests
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import RepoScope, create_repo, dev_context, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]

FILES = {
    # Controller gọi qua interface; implementation duy nhất nằm ở JdbcRepo.
    "src/main/java/app/Repo.java": """
package app;

public interface Repo {
    void save(String x);
}
""",
    "src/main/java/app/JdbcRepo.java": """
package app;

public class JdbcRepo implements Repo {
    public JdbcRepo() {}

    @Override
    public void save(String x) { write(x); }

    void write(String x) {}

    void unused() {}
}
""",
    "src/main/java/app/Controller.java": """
package app;

public class Controller {
    private final Repo repo;

    public Controller(Repo repo) { this.repo = repo; }

    @PostMapping("/save")
    public void handle() { repo.save("x"); }
}
""",
    "src/test/java/app/ControllerTest.java": """
package app;

import org.junit.jupiter.api.Test;

class ControllerTest {
    @Test
    void handles() { new Controller(new JdbcRepo()).handle(); }
}
""",
}

JAVA = "src/main/java/app"
SAVE_IMPL = f"{JAVA}/JdbcRepo.java::JdbcRepo.save(String)"
SAVE_IFACE = f"{JAVA}/Repo.java::Repo.save(String)"
WRITE = f"{JAVA}/JdbcRepo.java::JdbcRepo.write(String)"
HANDLE = f"{JAVA}/Controller.java::Controller.handle()"
TEST = "src/test/java/app/ControllerTest.java::ControllerTest.handles()"


@pytest.fixture()
def scope(session: Session, tmp_path: Path, write_repo: RepoWriter) -> RepoScope:
    ensure_dev_account(session)
    ctx = dev_context(session)
    root = write_repo(tmp_path / "shop", FILES)
    repo = create_repo(session, ctx, "shop", str(root))
    opened = open_repo(session, ctx, repo.id)
    scan_repo(session, opened)
    session.commit()
    return opened


@pytest.fixture()
def client(engine: Engine, scope: RepoScope) -> Iterator[TestClient]:
    with TestClient(create_app(make_session_factory(engine))) as c:
        yield c


def test_impact_goes_through_overridden_interface_method(scope: RepoScope) -> None:
    result = impact(scope, SAVE_IMPL)
    distances = {i.node.id: i.distance for i in result.affected}
    # JdbcRepo.save -OVERRIDES-> Repo.save <-CALLS- Controller.handle <-CALLS- test.
    assert distances == {SAVE_IFACE: 1, HANDLE: 2, TEST: 3}
    assert result.affected_tests_total == 1
    assert result.affected_entries == {"PostMapping": 1}


def test_impact_without_overrides_only_sees_direct_callers(scope: RepoScope) -> None:
    assert impact(scope, SAVE_IMPL, follow_overrides=False).affected == []


def test_tests_for_follows_overrides(scope: RepoScope) -> None:
    with_overrides = linked_tests(scope, WRITE)
    assert [(t.node.id, t.distance) for t in with_overrides.tests] == [(TEST, 4)]
    assert linked_tests(scope, WRITE, follow_overrides=False).tests == []


def test_trace_from_caller_to_implementation(scope: RepoScope) -> None:
    result = trace(scope, HANDLE, WRITE)
    assert result.distance == 3
    assert result.paths == [[HANDLE, SAVE_IFACE, SAVE_IMPL, WRITE]]
    kinds = {(e.source, e.target, e.kind) for e in result.edges}
    # Bước interface -> implementation trả về cạnh OVERRIDES gốc.
    assert (SAVE_IMPL, SAVE_IFACE, "OVERRIDES") in kinds
    assert trace(scope, HANDLE, WRITE, follow_overrides=False).distance is None


def test_changes_follow_overrides_like_impact(scope: RepoScope) -> None:
    # Dòng 8 của JdbcRepo.java là `save` (chuỗi trong FILES bắt đầu bằng một dòng trống).
    changed = [FileChange(f"{JAVA}/JdbcRepo.java", ((8, 8),))]
    with_overrides = changes(scope, changed)
    assert [n.id for n in with_overrides.changed] == [SAVE_IMPL]
    assert {i.node.id for i in with_overrides.affected} == {SAVE_IFACE, HANDLE, TEST}
    assert changes(scope, changed, follow_overrides=False).affected == []


def test_dead_code_skips_constructors_and_overrides(scope: RepoScope) -> None:
    names = {c.id for c in dead_code(scope).candidates}
    assert names == {f"{JAVA}/JdbcRepo.java::JdbcRepo.unused()"}


def test_api_accepts_follow_overrides(client: TestClient, scope: RepoScope) -> None:
    base = f"/api/repos/{scope.repo_id}"
    on = client.get(f"{base}/impact", params={"node": SAVE_IMPL})
    off = client.get(f"{base}/impact", params={"node": SAVE_IMPL, "follow_overrides": "false"})
    assert on.status_code == 200 and off.status_code == 200
    assert on.json()["affected_total"] == 3
    assert off.json()["affected_total"] == 0
    traced = client.get(f"{base}/trace", params={"source": HANDLE, "target": WRITE})
    assert traced.status_code == 200 and traced.json()["distance"] == 3
    tests = client.get(f"{base}/tests-for", params={"node": WRITE,
                                                    "follow_overrides": "false"})
    assert tests.status_code == 200 and tests.json()["total"] == 0


def test_api_graph_includes_overrides_on_request(client: TestClient, scope: RepoScope) -> None:
    url = f"/api/repos/{scope.repo_id}/graph"
    plain = client.get(url, params={"node": SAVE_IMPL}).json()
    assert not any(e["kind"] == "OVERRIDES" for e in plain["edges"])
    shown = client.get(url, params={"node": SAVE_IMPL, "overrides": True}).json()
    assert [(e["source"], e["target"]) for e in shown["edges"]
            if e["kind"] == "OVERRIDES"] == [(SAVE_IMPL, SAVE_IFACE)]
