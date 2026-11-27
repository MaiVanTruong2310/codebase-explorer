"""Người dùng của tenant này không đọc hay ghi được dữ liệu của tenant khác."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from explorer.core.errors import NotFoundError
from explorer.store.models import Edge, Membership, Tenant, User
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import TenantContext, create_repo, dev_context, list_repos, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]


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


def test_other_tenant_cannot_open_or_list_repo(session: Session, tmp_path: Path,
                                               write_repo: RepoWriter) -> None:
    ensure_dev_account(session)
    mine = dev_context(session)
    root = write_repo(tmp_path / "secret", {"a.py": "def f():\n    pass\n"})
    repo = create_repo(session, mine, "secret", str(root))
    scan_repo(session, open_repo(session, mine, repo.id))

    other = _other_tenant(session)
    with pytest.raises(NotFoundError):
        open_repo(session, other, repo.id)
    assert list_repos(session, other) == []
    with pytest.raises(NotFoundError):
        open_repo(session, mine, uuid.uuid4())


def test_edge_cannot_point_across_tenants(session: Session, tmp_path: Path,
                                          write_repo: RepoWriter) -> None:
    ensure_dev_account(session)
    mine = dev_context(session)
    root = write_repo(tmp_path / "r", {"a.py": "def f():\n    pass\n"})
    repo = create_repo(session, mine, "r", str(root))
    scan_repo(session, open_repo(session, mine, repo.id))

    other = _other_tenant(session)
    session.commit()
    # Khóa ngoại ghép (tenant_id, repo_id, id): cạnh của tenant khác không trỏ được vào node.
    session.add(Edge(tenant_id=other.tenant_id, repo_id=repo.id, source_id="a.py",
                     target_id="a.py::f", kind="CALLS", confidence="high", lines=[1]))
    with pytest.raises(IntegrityError):
        session.flush()
