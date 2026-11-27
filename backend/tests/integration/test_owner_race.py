"""Hai owner hạ quyền lẫn nhau cùng lúc: workspace vẫn phải còn một owner.

`ensure_owner_remains` khoá các dòng owner (FOR UPDATE). Giao dịch thứ hai chờ giao dịch thứ
nhất commit rồi mới đếm, nên thấy chỉ còn một owner và bị từ chối. Không khoá thì cả hai cùng
đếm được 2 owner và workspace mất hết owner.
"""

from __future__ import annotations

import threading

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from explorer.auth.workspaces import WorkspaceError, ensure_owner_remains
from explorer.store.db import make_session_factory
from explorer.store.models import Membership, Tenant, User


def _setup(session: Session) -> tuple[Tenant, User, User]:
    tenant = Tenant(slug="race", name="Race")
    a, b = User(email="a@race.test"), User(email="b@race.test")
    session.add_all([tenant, a, b])
    session.flush()
    session.add_all([Membership(tenant_id=tenant.id, user_id=u.id, role="owner")
                     for u in (a, b)])
    session.commit()
    return tenant, a, b


def _demote(db: Session, tenant: Tenant, user: User) -> None:
    member = db.get(Membership, (tenant.id, user.id))
    assert member is not None
    ensure_owner_remains(db, member, new_role="developer")
    member.role = "developer"


def test_concurrent_demotions_keep_one_owner(engine: Engine, session: Session) -> None:
    tenant, a, b = _setup(session)
    factory = make_session_factory(engine)
    first_locked = threading.Event()
    release_first = threading.Event()
    second_result: list[BaseException | None] = []

    def first() -> None:
        with factory() as db:
            _demote(db, tenant, a)
            first_locked.set()
            release_first.wait(timeout=10)
            db.commit()

    def second() -> None:
        first_locked.wait(timeout=10)
        with factory() as db:
            try:
                _demote(db, tenant, b)
                db.commit()
                second_result.append(None)
            except WorkspaceError as exc:
                db.rollback()
                second_result.append(exc)

    t1 = threading.Thread(target=first)
    t2 = threading.Thread(target=second)
    t1.start()
    t2.start()
    assert first_locked.wait(timeout=10)
    # Giao dịch thứ hai phải đang chờ khoá, chưa kết thúc.
    t2.join(timeout=1.0)
    assert t2.is_alive(), "giao dịch thứ hai không chờ khoá của giao dịch thứ nhất"
    release_first.set()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert len(second_result) == 1 and isinstance(second_result[0], WorkspaceError)
    session.expire_all()
    owners = session.scalars(select(Membership.user_id).where(
        Membership.tenant_id == tenant.id, Membership.role == "owner")).all()
    assert owners == [b.id]


def test_single_owner_cannot_demote_self(session: Session) -> None:
    tenant, a, b = _setup(session)
    member_b = session.get(Membership, (tenant.id, b.id))
    assert member_b is not None
    member_b.role = "admin"
    session.commit()
    member_a = session.get(Membership, (tenant.id, a.id))
    assert member_a is not None
    with pytest.raises(WorkspaceError):
        ensure_owner_remains(session, member_a, remove=True)
    # Không đổi vai trò owner (hoặc giữ owner) thì không cần kiểm.
    ensure_owner_remains(session, member_a, new_role="owner")
