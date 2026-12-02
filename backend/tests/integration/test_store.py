"""Quét một repo tự tạo vào Postgres rồi truy vấn cây, đồ thị lân cận và impact."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from explorer.analysis.graph import MAX_AMBIGUOUS_CANDIDATES
from explorer.store.models import Base, Edge, Node, Ref, Repo, Tenant, User
from explorer.store.queries import children, impact, neighborhood
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import RepoScope, create_repo, dev_context, open_repo
from explorer.worker.scan_orchestrator import FAILED, READY, scan_repo

N_GET = MAX_AMBIGUOUS_CANDIDATES + 1

FILES = {
    "app/__init__.py": "",
    "app/util.py": '''
def helper():
    return 1

class A:
    def save(self):
        helper()

class B:
    def save(self):
        pass
''',
    "app/service.py": '''
from .util import helper

def handle():
    return helper()

def api(obj):
    obj.save()
    return handle()
''',
    "app/many.py": "".join(f"class G{i}:\n    def get(self):\n        pass\n"
                           for i in range(N_GET)),
    "main.py": '''
from app.service import api

def run(o):
    o.get()
    return api(None)
''',
}


RepoWriter = Callable[[Path, dict[str, str]], Path]


def _scan(session: Session, root: Path, name: str = "demo") -> RepoScope:
    ensure_dev_account(session)
    ctx = dev_context(session)
    repo = create_repo(session, ctx, name, str(root))
    scope = open_repo(session, ctx, repo.id)
    scan_repo(session, scope)
    return scope


def _count(session: Session, model: type[Base]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_seed_is_idempotent(session: Session) -> None:
    first = ensure_dev_account(session)
    second = ensure_dev_account(session)
    session.commit()
    assert first.id == second.id
    assert _count(session, Tenant) == 1 and _count(session, User) == 1
    assert first.password_hash is None


def test_scan_writes_graph_and_rescan_replaces(session: Session, tmp_path: Path,
                                               write_repo: RepoWriter) -> None:
    root = write_repo(tmp_path / "demo", FILES)
    scope = _scan(session, root)
    assert scope.repo.status == READY and scope.repo.stats is not None
    stats = scope.repo.stats
    assert _count(session, Node) == sum(stats["nodes"].values())
    assert _count(session, Edge) == sum(stats["edges"].values())
    assert _count(session, Ref) == stats["refs"] == 1

    (root / "app" / "service.py").write_text("def handle():\n    return 1\n", encoding="utf-8")
    scan_repo(session, scope)
    ids = set(session.scalars(select(Node.id)))
    assert "app/service.py::handle" in ids and "app/service.py::api" not in ids


def test_scan_missing_directory_marks_failed(session: Session, tmp_path: Path,
                                             write_repo: RepoWriter) -> None:
    ensure_dev_account(session)
    ctx = dev_context(session)
    repo = create_repo(session, ctx, "gone", str(tmp_path / "missing"))
    with pytest.raises(NotADirectoryError):
        scan_repo(session, open_repo(session, ctx, repo.id))
    assert repo.status == FAILED and repo.error


def test_tree_children_order(session: Session, tmp_path: Path,
                             write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    top = children(scope)
    assert [(n.id, n.kind, n.has_children) for n in top] == [
        ("app", "directory", True), ("main.py", "file", True)]
    util = children(scope, "app/util.py")
    assert [n.id for n in util] == ["app/util.py::helper", "app/util.py::A", "app/util.py::B"]
    assert util[0].has_children is False and util[1].has_children is True


def test_neighborhood(session: Session, tmp_path: Path,
                      write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    hood = neighborhood(scope, "app/service.py::api")
    ids = {n.id for n in hood.nodes}
    # gọi tới: handle (high), A.save/B.save (low, obj.save có 2 ứng viên); bị gọi bởi: run
    assert ids == {"app/service.py::api", "app/service.py::handle", "app/util.py::A.save",
                   "app/util.py::B.save", "main.py::run"}
    conf = {(e.source, e.target): e.confidence for e in hood.edges}
    assert conf[("app/service.py::api", "app/util.py::A.save")] == "low"
    assert conf[("main.py::run", "app/service.py::api")] == "high"
    high_only = neighborhood(scope, "app/service.py::api", min_confidence="high")
    assert "app/util.py::A.save" not in {n.id for n in high_only.nodes}

    run = neighborhood(scope, "main.py::run")
    assert [(r.name, len(r.candidates)) for r in run.refs] == [("get", N_GET)]


def test_neighborhood_of_class_includes_members(session: Session, tmp_path: Path,
                                                write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    # Class A không bị gọi trực tiếp; method A.save gọi helper.
    hood = neighborhood(scope, "app/util.py::A")
    assert hood.members == ["app/util.py::A", "app/util.py::A.save"]
    ids = {n.id for n in hood.nodes}
    assert {"app/util.py::A.save", "app/util.py::helper", "app/service.py::api"} <= ids
    only_class = neighborhood(scope, "app/util.py::A", members=False)
    assert [n.id for n in only_class.nodes] == ["app/util.py::A"]
    # Hàm thường không đổi hành vi.
    assert neighborhood(scope, "app/util.py::helper").members == ["app/util.py::helper"]


def test_impact(session: Session, tmp_path: Path,
                write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    result = impact(scope, "app/util.py::helper")
    got = {(i.node.id, i.distance) for i in result.affected}
    # helper <- handle <- api <- run; helper <- A.save (cùng file, high)
    assert got == {("app/util.py::A.save", 1), ("app/service.py::handle", 1),
                   ("app/service.py::api", 2), ("main.py::run", 3)}
    assert {i.node.id for i in impact(scope, "app/util.py::helper", depth=1).affected} == {
        "app/util.py::A.save", "app/service.py::handle"}

    # Sửa cả file many.py: không có cạnh tới, nhưng có một ref "o.get()" có thể gọi vào.
    many = impact(scope, "app/many.py")
    assert many.affected == []
    assert [(r.source, r.name) for r in many.possible_refs] == [("main.py::run", "get")]
    assert "app/many.py::G0.get" in many.changed


def test_impact_and_changes_skip_nodes_that_vanished(session: Session, tmp_path: Path,
                                                     write_repo: RepoWriter,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Quét lại ghi đồ thị mới giữa lúc walk và lúc đọc node: id trong kết quả walk không còn
    trong bảng node thì bị bỏ qua, không làm request lỗi 500 (KeyError)."""
    import importlib

    from explorer.store.queries.changes import FileChange

    # `explorer.store.queries` re-xuất hàm cùng tên với module, nên lấy module qua importlib.
    changes_mod: Any = importlib.import_module("explorer.store.queries.changes")
    impact_mod: Any = importlib.import_module("explorer.store.queries.impact")

    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    real_walk = impact_mod.walk

    def ghost_walk(*args: object, **kwargs: object) -> dict[str, int]:
        found: dict[str, int] = real_walk(*args, **kwargs)
        found["app/ghost.py::gone"] = 9
        return found

    monkeypatch.setattr(impact_mod, "walk", ghost_walk)
    monkeypatch.setattr(changes_mod, "walk", ghost_walk)
    got = {i.node.id for i in impact(scope, "app/util.py::helper").affected}
    assert "app/ghost.py::gone" not in got and "main.py::run" in got
    res = changes_mod.changes(scope, [FileChange("app/util.py")])
    assert "app/ghost.py::gone" not in {i.node.id for i in res.affected}


def test_neighborhood_caps_and_huge_id_lists(session: Session, tmp_path: Path,
                                             write_repo: RepoWriter,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """Danh sách id dài hơn giới hạn 65.535 bind parameter vẫn truy vấn được (mảng một tham
    số), và đồ thị lân cận quá lớn bị từ chối thay vì trả cả repo."""
    import importlib

    from explorer.core.errors import InvalidQueryError
    from explorer.store.queries.rows import in_ids

    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    ids = [f"ghost/{i}.py" for i in range(70_000)] + ["app/util.py::helper"]
    found = session.scalars(select(Node.id).where(Node.tenant_id == scope.tenant_id,
                                                  Node.repo_id == scope.repo_id,
                                                  in_ids(Node.id, ids))).all()
    assert found == ["app/util.py::helper"]

    graph_mod = importlib.import_module("explorer.store.queries.graph")
    monkeypatch.setattr(graph_mod, "MAX_NODES", 2)
    with pytest.raises(InvalidQueryError, match="node"):
        neighborhood(scope, "app/util.py::helper", depth=3)


def test_impact_min_confidence(session: Session, tmp_path: Path,
                               write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    # B.save chỉ được gọi qua cạnh low (obj.save ambiguous).
    assert impact(scope, "app/util.py::B.save").affected == []
    low = impact(scope, "app/util.py::B.save", min_confidence="low")
    assert {i.node.id for i in low.affected} == {"app/service.py::api", "main.py::run"}


def test_bad_query_arguments(session: Session, tmp_path: Path,
                             write_repo: RepoWriter) -> None:
    scope = _scan(session, write_repo(tmp_path / "demo", FILES))
    with pytest.raises(ValueError):
        impact(scope, "app/util.py::helper", depth=0)
    with pytest.raises(ValueError):
        neighborhood(scope, "app/util.py::helper", min_confidence="sure")


def test_lock_tenant_refreshes_stale_object_and_unique_github_repo(session: Session) -> None:
    """`lock_tenant` phải nạp lại gói từ DB (execute mà bỏ kết quả thì không), và một repo GitHub
    không thêm hai lần được trong cùng workspace (ràng buộc unique ở DB)."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from explorer.auth.seats import lock_tenant

    ensure_dev_account(session)
    session.commit()
    tenant = session.scalar(select(Tenant))
    assert tenant is not None
    tenant_id, before = tenant.id, tenant.plan
    with Session(session.get_bind()) as other:  # phiên khác (Operator duyệt nâng gói)
        other.execute(text("UPDATE tenants SET plan = 'enterprise'"))
        other.commit()
    assert tenant.plan == before  # đối tượng trong identity map còn cũ
    fresh = lock_tenant(session, tenant_id)
    assert fresh is not None and fresh.plan == "enterprise" and tenant.plan == "enterprise"

    session.add(Repo(tenant_id=tenant_id, name="a", source_url="https://github.com/o/a",
                     github_repo_id=7))
    session.commit()
    session.add(Repo(tenant_id=tenant_id, name="b", source_url="https://github.com/o/a",
                     github_repo_id=7))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
