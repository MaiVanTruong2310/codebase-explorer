"""Các truy vấn đồ thị mới không đọc được repo của tenant khác."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.core.errors import NotFoundError
from explorer.store.db import make_session_factory
from explorer.store.models import Membership, Repo, Tenant, User
from explorer.store.queries import (
    FileChange,
    architecture,
    changes,
    dead_code,
    file_neighbors,
    impact,
    trace,
)
from explorer.store.queries import tests_for as linked_tests
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import RepoScope, TenantContext, create_repo, dev_context, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]

FILES = {
    "a.py": "def f():\n    return g()\n\n\ndef g():\n    return 1\n",
    "test_a.py": "from a import f\n\n\ndef test_f():\n    assert f() == 1\n",
}


def _other_tenant(session: Session) -> TenantContext:
    tenant = Tenant(slug="other", name="Công ty khác")
    session.add(tenant)
    session.flush()
    user = User(email="other@example.invalid")
    session.add(user)
    session.flush()
    session.add(Membership(tenant_id=tenant.id, user_id=user.id, role="developer"))
    session.flush()
    return TenantContext(tenant.id, user.id, "developer")


@pytest.fixture()
def other_repo(session: Session, tmp_path: Path, write_repo: RepoWriter) -> Repo:
    """Repo đã quét của tenant khác; tài khoản test (dev) không có quyền với nó."""
    ensure_dev_account(session)
    other = _other_tenant(session)
    root = write_repo(tmp_path / "secret", FILES)
    repo = create_repo(session, other, "secret", str(root))
    scan_repo(session, open_repo(session, other, repo.id))
    session.commit()
    return repo


def test_queries_filter_by_tenant_even_with_forged_scope(session: Session,
                                                         other_repo: Repo) -> None:
    """Phòng thủ nhiều lớp: dù ai đó dựng được RepoScope với tenant của mình và repo_id của
    tenant khác (bỏ qua open_repo), truy vấn vẫn không thấy node nào."""
    mine = dev_context(session)
    with pytest.raises(NotFoundError):
        open_repo(session, mine, other_repo.id)
    forged = RepoScope(session, mine.tenant_id, other_repo.id, other_repo)
    with pytest.raises(NotFoundError):
        file_neighbors(forged, "a.py")
    with pytest.raises(NotFoundError):
        linked_tests(forged, "a.py::f")
    with pytest.raises(NotFoundError):
        impact(forged, "a.py::f")
    with pytest.raises(NotFoundError):
        trace(forged, "test_a.py::test_f", "a.py::g")
    # Các truy vấn cấp repo không tra một node cụ thể: phải trả kết quả rỗng.
    overview = architecture(forged)
    assert overview.node_counts == {} and overview.edge_counts == {}
    assert overview.hotspots == [] and overview.tests_total == 0
    assert dead_code(forged).candidates == []
    changed = changes(forged, [FileChange("a.py")])
    assert changed.changed == [] and changed.unknown_files == ["a.py"]


def test_owner_sees_results(session: Session, other_repo: Repo) -> None:
    """Đối chứng: chủ repo thấy kết quả, nên 404 ở các test khác là do tenant, không phải
    do repo rỗng."""
    owner = session.scalars(select(Membership).join(User, User.id == Membership.user_id)
                            .where(User.email == "other@example.invalid")).one()
    scope = open_repo(session, TenantContext.of(owner), other_repo.id)
    assert [t.node.id for t in linked_tests(scope, "a.py::g").tests] == ["test_a.py::test_f"]
    assert trace(scope, "test_a.py::test_f", "a.py::g").distance == 2
    assert [n.file.id for n in file_neighbors(scope, "a.py").incoming] == ["test_a.py"]
    assert architecture(scope).tests_total == 1
    assert [n.id for n in changes(scope, [FileChange("a.py")]).changed] == ["a.py"]


@pytest.fixture()
def client(engine: Engine, other_repo: Repo) -> Iterator[TestClient]:
    with TestClient(create_app(make_session_factory(engine))) as c:
        yield c


def test_api_repo_level_endpoints_return_404_for_other_tenants_repo(
        client: TestClient, other_repo: Repo) -> None:
    base = f"/api/repos/{other_repo.id}"
    for res in (client.get(f"{base}/architecture"), client.get(f"{base}/dead-code"),
                client.post(f"{base}/changes", json={"files": [{"path": "a.py"}]})):
        assert res.status_code == 404
        assert res.json() == {"detail": "không tìm thấy"}


@pytest.mark.parametrize(("endpoint", "params"), [
    ("file-neighbors", {"node": "a.py"}),
    ("tests-for", {"node": "a.py::f"}),
    ("impact", {"node": "a.py::f"}),
    ("trace", {"source": "test_a.py::test_f", "target": "a.py::g"}),
])
def test_api_returns_404_for_other_tenants_repo(client: TestClient, other_repo: Repo,
                                                endpoint: str, params: dict[str, str]) -> None:
    res = client.get(f"/api/repos/{other_repo.id}/{endpoint}", params=params)
    assert res.status_code == 404
    assert res.json() == {"detail": "không tìm thấy"}
