"""Thông báo trong console (notifications/service.py, /api/me/notifications)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_auth_api import (
    PASSWORD,
    force_plan,
    invite_and_accept,
    register,
    register_verified,
)

from explorer.auth.audit import record
from explorer.notifications.service import MAX_PER_USER
from explorer.store.models import Membership, Notification

NEW_PASSWORD = "mat-khau-moi-rat-dai-2"


def _items(c: TestClient, **params: Any) -> list[dict[str, Any]]:
    res = c.get("/api/me/notifications", params=params)
    assert res.status_code == 200, res.text
    items: list[dict[str, Any]] = res.json()["items"]
    return items


def _kinds(c: TestClient) -> list[str]:
    return [n["kind"] for n in _items(c)]


def _unread(c: TestClient) -> int:
    res = c.get("/api/me/notifications/unread-count")
    assert res.status_code == 200, res.text
    count: int = res.json()["unread_count"]
    return count


def test_member_changes_notify_the_target(app_factory: Callable[[], TestClient],
                                          no_fallback: None) -> None:
    owner = app_factory()
    register_verified(owner, email="owner@acme.vn", company="Acme")
    member = app_factory()
    dev = invite_and_accept(owner, member, "dev@acme.vn", role="developer")

    # Người mời biết lời mời đã được nhận; người nhận không tự nhận thông báo về mình.
    accepted = _items(owner)
    assert [n["kind"] for n in accepted] == ["invite.accepted"]
    assert accepted[0]["params"]["email"] == "dev@acme.vn"
    assert accepted[0]["tenant_name"] == "Acme"
    assert _kinds(member) == []

    # Vai trò admin chỉ có ở Enterprise (core/plans.py): mời ở Teams rồi chuyển gói.
    force_plan(owner, "enterprise")
    assert owner.patch(f"/api/admin/users/{dev['id']}",
                       json={"role": "admin"}).status_code == 200
    changed = _items(member)
    assert [n["kind"] for n in changed] == ["member.role_changed"]
    assert changed[0]["params"] == {"from": "developer", "to": "admin", "actor": "Quản trị"}
    assert changed[0]["read_at"] is None
    # Người làm không nhận thông báo về thao tác của chính mình.
    assert _kinds(owner) == ["invite.accepted"]

    owner.patch(f"/api/admin/users/{dev['id']}", json={"is_active": False})
    owner.patch(f"/api/admin/users/{dev['id']}", json={"is_active": True})
    assert _kinds(member) == ["member.reactivated", "member.deactivated",
                              "member.role_changed"]
    assert _unread(member) == 3

    # Bị gỡ khỏi workspace vẫn đọc được thông báo của workspace đó.
    assert owner.delete(f"/api/admin/users/{dev['id']}").status_code == 204
    removed = _items(member)[0]
    assert removed["kind"] == "member.removed"
    assert removed["tenant_name"] == "Acme"


def test_read_delete_and_isolation(app_factory: Callable[[], TestClient],
                                   no_fallback: None) -> None:
    owner = app_factory()
    register_verified(owner, email="owner@acme.vn", company="Acme")
    member = app_factory()
    dev = invite_and_accept(owner, member, "dev@acme.vn")
    force_plan(owner, "enterprise")
    for role in ("admin", "developer", "read_only"):
        owner.patch(f"/api/admin/users/{dev['id']}", json={"role": role})
    assert _unread(member) == 3

    # Phân trang bằng next_before.
    first = member.get("/api/me/notifications", params={"limit": 2}).json()
    assert len(first["items"]) == 2 and first["unread_count"] == 3
    rest = _items(member, limit=2, before=first["next_before"])
    assert len(rest) == 1
    assert {n["id"] for n in first["items"]}.isdisjoint({rest[0]["id"]})

    newest = first["items"][0]["id"]
    assert member.post(f"/api/me/notifications/{newest}/read").status_code == 204
    assert _unread(member) == 2
    assert [n["id"] for n in _items(member, unread_only=True)] == [
        first["items"][1]["id"], rest[0]["id"]]
    read_at = _items(member)[0]["read_at"]
    assert read_at is not None
    # Đọc lại không đổi thời điểm đọc.
    member.post(f"/api/me/notifications/{newest}/read")
    assert _items(member)[0]["read_at"] == read_at

    # Người khác không đọc, không xoá được thông báo này (404 như không tồn tại).
    assert owner.post(f"/api/me/notifications/{newest}/read").status_code == 404
    assert owner.delete(f"/api/me/notifications/{newest}").status_code == 404
    assert owner.post(f"/api/me/notifications/{uuid.uuid4()}/read").status_code == 404
    assert newest not in {n["id"] for n in _items(owner)}
    # `before` thuộc người khác thì coi như không có: trả trang đầu của chính mình.
    assert _items(owner, before=newest) == _items(owner)

    res = member.post("/api/me/notifications/read-all")
    assert res.status_code == 200 and res.json() == {"unread_count": 0}
    assert _unread(member) == 0
    assert _unread(owner) == 1  # invite.accepted của owner không bị đánh dấu

    assert member.delete(f"/api/me/notifications/{newest}").status_code == 204
    assert member.delete(f"/api/me/notifications/{newest}").status_code == 404
    assert len(_items(member)) == 2


def test_security_events_notify_even_when_self(app_factory: Callable[[], TestClient],
                                               no_fallback: None) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    res = c.post("/api/me/password", json={"current_password": PASSWORD,
                                           "new_password": NEW_PASSWORD})
    assert res.status_code == 204, res.text
    note = _items(c)[0]
    assert note["kind"] == "account.password_changed"
    assert note["tenant_id"] is None and note["tenant_name"] is None
    assert "actor" not in note["params"]  # người nhận chính là người làm


def test_requires_login(app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    assert c.get("/api/me/notifications").status_code == 401
    assert c.get("/api/me/notifications/unread-count").status_code == 401


def _ids(c: TestClient) -> tuple[uuid.UUID, uuid.UUID]:
    me = c.get("/api/me").json()
    return uuid.UUID(me["id"]), uuid.UUID(me["tenant_id"])


def test_plan_events_go_to_active_managers(app_factory: Callable[[], TestClient],
                                           no_fallback: None, session: Session) -> None:
    owner = app_factory()
    register_verified(owner, email="owner@acme.vn", company="Acme")
    admin_c, dev_c, off_c = app_factory(), app_factory(), app_factory()
    admin = invite_and_accept(owner, admin_c, "admin@acme.vn")
    invite_and_accept(owner, dev_c, "dev@acme.vn")
    off = invite_and_accept(owner, off_c, "off@acme.vn")
    force_plan(owner, "enterprise")
    for who in (admin, off):
        owner.patch(f"/api/admin/users/{who['id']}", json={"role": "admin"})
    owner.patch(f"/api/admin/users/{off['id']}", json={"is_active": False})
    _, tenant_id = _ids(owner)

    record(session, "workspace.plan_expired", tenant_id=tenant_id,
           details={"from": "teams", "to": "starter", "expired_at": "2026-12-01"})
    session.commit()

    assert _kinds(owner)[0] == "workspace.plan_expired"
    assert _kinds(admin_c)[0] == "workspace.plan_expired"
    assert "workspace.plan_expired" not in _kinds(dev_c)
    assert "workspace.plan_expired" not in _kinds(off_c)
    assert _items(owner)[0]["params"] == {"from": "teams", "to": "starter"}
    inactive = session.scalar(select(Membership.is_active).where(
        Membership.tenant_id == tenant_id, Membership.user_id == uuid.UUID(off["id"])))
    assert inactive is False


def test_rollback_leaves_no_notification(app_factory: Callable[[], TestClient],
                                         no_fallback: None, session: Session) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    user_id, _ = _ids(c)
    record(session, "account.mfa_enabled", actor_id=user_id, target_id=user_id)
    session.flush()
    assert session.scalar(select(func.count()).select_from(Notification)
                          .where(Notification.user_id == user_id)) == 1
    session.rollback()
    assert _items(c) == []


def test_old_and_overflow_rows_are_pruned(app_factory: Callable[[], TestClient],
                                          no_fallback: None, session: Session) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    user_id, _ = _ids(c)
    now = datetime.now(UTC)
    old = [Notification(user_id=user_id, kind="account.mfa_enabled",
                        created_at=now - timedelta(days=100 + i)) for i in range(5)]
    recent = [Notification(user_id=user_id, kind="account.mfa_enabled",
                           created_at=now - timedelta(minutes=10 + i))
              for i in range(MAX_PER_USER)]
    session.add_all(old + recent)
    session.commit()
    oldest_recent = recent[-1].id

    record(session, "account.mfa_disabled", actor_id=user_id, target_id=user_id)
    session.commit()

    rows = session.scalars(select(Notification).where(Notification.user_id == user_id)).all()
    assert len(rows) == MAX_PER_USER
    ids = {r.id for r in rows}
    assert not ids & {o.id for o in old}
    assert oldest_recent not in ids
    assert _kinds(c)[0] == "account.mfa_disabled"
