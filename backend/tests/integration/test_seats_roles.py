"""Seat theo gói (auth/seats.py, core/plans.py) và quyền quét lại repo theo vai trò
(auth/rbac.py::can_rescan, api/routers/repos.py::rescan)."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, force_plan, invite_and_accept, register

from explorer.auth.seats import ensure_seat_available
from explorer.billing import contracts
from explorer.core.errors import PlanLimitError
from explorer.store.db import make_session_factory
from explorer.store.models import Invite, Membership, Repo, Tenant, User

RepoWriter = Callable[[Path, dict[str, str]], Path]


def _invite(c: TestClient, email: str, role: str = "developer") -> Any:
    return c.post("/api/admin/invites", json={"email": email, "role": role})


def _token(res: Any) -> str:
    assert res.status_code == 201, res.text
    token: str = res.json()["link"].rsplit("/", 1)[1]
    return token


def _plan(c: TestClient) -> dict[str, Any]:
    body: dict[str, Any] = c.get("/api/tenant/plan").json()
    return body


@pytest.fixture()
def teams_two_seats(monkeypatch: pytest.MonkeyPatch) -> None:
    """Teams chỉ 2 seat, để thử hạn mức mà không phải mời 500 người. Workspace trong các test
    này lên Teams không qua thanh toán (`plan_seats` trống) nên hạn mức là mức trần của
    billing/contracts.py::teams_seat_limit; hạ mức trần đó xuống 2."""
    monkeypatch.setattr(contracts, "TEAMS_MAX_SEATS", 2)


# --- Seat ---

def test_starter_has_one_seat(app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    plan = _plan(owner)
    assert plan["max_members"] == 1 and plan["seats_used"] == 1
    res = _invite(owner, "dev@acme.vn")
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    assert owner.get("/api/admin/invites").json() == []  # không tạo lời mời nào


def test_pending_invites_hold_seats(app_factory: Callable[[], TestClient], no_fallback: None,
                                    teams_two_seats: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    _token(_invite(owner, "a@acme.vn"))
    assert _plan(owner)["seats_used"] == 2
    # Lời mời đang chờ giữ chỗ: mời người thứ ba bị chặn.
    assert _invite(owner, "b@acme.vn").status_code == 403
    # Mời lại cùng email thu hồi lời mời cũ, không tốn thêm chỗ.
    _token(_invite(owner, "a@acme.vn"))
    assert _plan(owner)["seats_used"] == 2
    # Thu hồi lời mời thì trả chỗ.
    pending = [i for i in owner.get("/api/admin/invites").json() if i["status"] == "pending"]
    assert owner.delete(f"/api/admin/invites/{pending[0]['id']}").status_code == 204
    assert _plan(owner)["seats_used"] == 1
    _token(_invite(owner, "b@acme.vn"))


def test_expired_invite_frees_seat(app_factory: Callable[[], TestClient], no_fallback: None,
                                   teams_two_seats: None, session: Session) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    _token(_invite(owner, "a@acme.vn"))
    inv = session.scalar(select(Invite).where(Invite.email == "a@acme.vn"))
    assert inv is not None
    inv.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    assert _plan(owner)["seats_used"] == 1
    _token(_invite(owner, "b@acme.vn"))


def test_accept_blocked_after_downgrade(app_factory: Callable[[], TestClient],
                                        no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    token = _token(_invite(owner, "dev@acme.vn"))
    # Owner không tự hạ được khi lời mời đang chờ làm số seat vượt gói Pro (1 seat).
    assert owner.put("/api/tenant/plan", json={"plan": "pro"}).status_code == 403
    # Gói bị hạ không qua owner (hết hạn, Operator): giả lập bằng cách đặt thẳng trong DB.
    force_plan(owner, "pro")
    res = app_factory().post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"
    # Không tạo dở tài khoản: nâng gói lại thì nhận được bằng đúng link đó.
    force_plan(owner, "teams")
    res = app_factory().post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 201, res.text


def test_downgrade_keeps_existing_members(app_factory: Callable[[], TestClient],
                                          no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    member = app_factory()
    invite_and_accept(owner, member, "dev@acme.vn")
    # Owner không tự hạ được khi còn thành viên vượt hạn mức Starter (1 người).
    assert owner.put("/api/tenant/plan", json={"plan": "starter"}).status_code == 403
    assert _plan(owner)["plan"] == "teams"
    # Gói bị hạ không qua owner (hết hạn, Operator): không gỡ ai, người đã vào vẫn dùng được;
    # chỉ không mời thêm.
    force_plan(owner, "starter")
    assert len(owner.get("/api/admin/users").json()) == 2
    assert member.get("/api/me").json()["tenant_name"] == "Acme Việt Nam"
    plan = _plan(owner)
    assert plan["seats_used"] == 2 and plan["max_members"] == 1
    assert _invite(owner, "x@acme.vn").status_code == 403


def test_concurrent_accepts_respect_seat_limit(engine: Engine, session: Session) -> None:
    """Hai giao dịch cùng giữ chỗ cuối cùng: đúng một giao dịch thành công.

    Gói 2 seat, owner đã dùng 1. Giao dịch đầu khoá dòng tenants, thêm thành viên rồi chờ;
    giao dịch sau phải chờ khoá, đến khi giao dịch đầu commit thì đếm được 2 và bị chặn.
    Không khoá thì cả hai cùng đếm được 1 và workspace có 3 người. Gọi thẳng
    `ensure_seat_available` thay vì qua lời mời để điều khiển được thứ tự."""
    tenant = Tenant(slug="seat-race", name="Seat race", plan="teams", plan_seats=2)
    owner, a, b = (User(email=f"{n}@seat.test") for n in ("owner", "a", "b"))
    session.add_all([tenant, owner, a, b])
    session.flush()
    session.add(Membership(tenant_id=tenant.id, user_id=owner.id, role="owner"))
    session.commit()

    factory = make_session_factory(engine)
    first_locked = threading.Event()
    release_first = threading.Event()
    results: dict[str, BaseException | None] = {}

    def join(name: str, user: User, *, hold: bool) -> None:
        with factory() as db:
            try:
                if not hold:
                    first_locked.wait(timeout=10)
                ensure_seat_available(db, tenant.id)
                db.add(Membership(tenant_id=tenant.id, user_id=user.id, role="developer"))
                db.flush()
                if hold:
                    first_locked.set()
                    release_first.wait(timeout=10)
                db.commit()
                results[name] = None
            except PlanLimitError as exc:
                db.rollback()
                results[name] = exc
            finally:
                first_locked.set()

    t1 = threading.Thread(target=join, args=("a", a), kwargs={"hold": True})
    t2 = threading.Thread(target=join, args=("b", b), kwargs={"hold": False})
    t1.start()
    t2.start()
    first_locked.wait(timeout=10)
    # Người sau đang chờ khoá dòng tenants; thả người đầu commit.
    t2.join(timeout=1)
    assert t2.is_alive(), "giao dịch thứ hai phải chờ khoá"
    release_first.set()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert results["a"] is None
    assert isinstance(results["b"], PlanLimitError)
    session.expire_all()
    count = len(session.scalars(select(Membership).where(Membership.tenant_id == tenant.id))
                .all())
    assert count == 2


# --- Xoá repo ---

def test_delete_repo_frees_slot(app_factory: Callable[[], TestClient], no_fallback: None,
                                tmp_path: Path, write_repo: RepoWriter) -> None:
    """Starter chỉ 1 repo: xoá repo cũ thì thêm được repo khác. Chỉ owner/admin xoá được."""
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    rid = _repo(owner, tmp_path, write_repo)
    other = write_repo(tmp_path / "other", {"b.py": "def g():\n    pass\n"})
    res = owner.post("/api/repos", json={"path": str(other)})
    assert res.status_code == 403 and res.json()["code"] == "plan_limit"

    assert owner.delete(f"/api/repos/{rid}").status_code == 204
    assert owner.get(f"/api/repos/{rid}").status_code == 404
    assert owner.get("/api/repos").json() == []
    actions = [e["action"] for e in owner.get("/api/admin/audit").json()["items"]]
    assert "repo.deleted" in actions
    assert owner.post("/api/repos", json={"path": str(other)}).status_code == 201


def test_delete_repo_waits_for_row_lock(app_factory: Callable[[], TestClient],
                                        no_fallback: None, tmp_path: Path,
                                        write_repo: RepoWriter, session: Session) -> None:
    """`delete_repo` khoá dòng repos rồi đọc lại: giao dịch khác đang giữ dòng (lượt quét vừa
    chiếm, hay request xoá khác) thì chờ, và thấy trạng thái mới thay vì bản đã đọc ở ScopeDep."""
    owner = app_factory()
    register(owner, email="owner@acme.vn")
    rid = _repo(owner, tmp_path, write_repo)
    results: dict[str, int] = {}

    def delete() -> None:
        results["status"] = owner.delete(f"/api/repos/{rid}").status_code

    # Lượt quét chiếm repo trong lúc request xoá chờ khoá: xoá phải trả 409.
    repo = session.scalar(select(Repo).where(Repo.id == uuid.UUID(rid)).with_for_update())
    assert repo is not None
    worker = threading.Thread(target=delete)
    worker.start()
    worker.join(timeout=1)
    assert worker.is_alive(), "request xoá phải chờ khoá dòng repos"
    repo.status, repo.scanning_started_at = "scanning", datetime.now(UTC)
    session.commit()
    worker.join(timeout=10)
    assert results["status"] == 409

    # Request xoá khác xoá trước trong lúc request này chờ khoá: trả 404, không phải 500.
    repo = session.scalar(select(Repo).where(Repo.id == uuid.UUID(rid)).with_for_update())
    assert repo is not None
    repo.status, repo.scanning_started_at = "ready", None
    worker = threading.Thread(target=delete)
    worker.start()
    worker.join(timeout=1)
    assert worker.is_alive(), "request xoá phải chờ khoá dòng repos"
    session.delete(repo)
    session.commit()
    worker.join(timeout=10)
    assert results["status"] == 404


def test_developer_cannot_delete_repo(app_factory: Callable[[], TestClient],
                                      no_fallback: None, tmp_path: Path,
                                      write_repo: RepoWriter) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")
    dev = app_factory()
    invite_and_accept(admin, dev, "dev@acme.vn")
    rid = _repo(admin, tmp_path, write_repo)
    assert dev.delete(f"/api/repos/{rid}").status_code == 403
    assert admin.get(f"/api/repos/{rid}").status_code == 200


# --- Quyền quét lại ---

def _repo(admin: TestClient, tmp_path: Path, write_repo: RepoWriter) -> str:
    root = write_repo(tmp_path / "proj", {"a.py": "def f():\n    pass\n"})
    res = admin.post("/api/repos", json={"path": str(root)})
    assert res.status_code == 201, res.text
    rid: str = res.json()["id"]
    return rid


def _age_scan(session: Session, rid: str, minutes: int) -> None:
    repo = session.get(Repo, uuid.UUID(rid))
    assert repo is not None
    session.refresh(repo)  # API vừa quét ở phiên khác
    assert repo.scanned_at is not None
    repo.scanned_at = repo.scanned_at - timedelta(minutes=minutes)
    session.commit()


def test_rescan_permissions(app_factory: Callable[[], TestClient], no_fallback: None,
                            tmp_path: Path, write_repo: RepoWriter, session: Session) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")  # Teams: developer quét lại được
    dev = app_factory()
    invite_and_accept(admin, dev, "dev@acme.vn", role="developer")
    rid = _repo(admin, tmp_path, write_repo)

    # Owner/admin quét lại bất cứ lúc nào.
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 200
    # Developer: repo vừa quét thì phải chờ; qua khoảng chờ thì được.
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 429
    _age_scan(session, rid, 11)
    ok = dev.post(f"/api/repos/{rid}/scan")
    assert ok.status_code == 200, ok.text
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 429

    # Repo đang quét (lượt chiếm còn hiệu lực): người không phải admin nhận 409. Lượt chiếm quá
    # hạn thì không tính (xem tests/unit/test_upstream_errors.py::test_is_scanning_...).
    repo = session.get(Repo, uuid.UUID(rid))
    assert repo is not None
    session.refresh(repo)
    repo.status, repo.scanning_started_at = "scanning", datetime.now(UTC)
    session.commit()
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 409
    # Lượt quét còn hiệu lực chặn cả admin (chiếm nguyên tử); quá hạn thì ai cũng quét lại được.
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 409
    repo.scanning_started_at = datetime.now(UTC) - timedelta(hours=1)
    session.commit()
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 200

    events = [e for e in admin.get("/api/admin/audit",
                                   params={"action": "repo.rescanned"}).json()["items"]]
    assert [e["actor"]["email"] for e in events] == ["owner@acme.vn", "dev@acme.vn",
                                                    "owner@acme.vn"]


def test_enterprise_rescan_needs_maintainer(app_factory: Callable[[], TestClient],
                                            no_fallback: None, tmp_path: Path,
                                            write_repo: RepoWriter, session: Session) -> None:
    """Enterprise: repo mới mặc định manual; developer không quét lại được trừ khi có quyền
    maintainer (cấp riêng hoặc qua nhóm); read_only cũng quét được nếu là maintainer."""
    admin = app_factory()
    register(admin, email="owner@acme.vn", plan="enterprise")
    dev = app_factory()
    invite_and_accept(admin, dev, "dev@acme.vn", role="developer")
    viewer = app_factory()
    viewer_me = invite_and_accept(admin, viewer, "ro@acme.vn", role="read_only")
    rid = _repo(admin, tmp_path, write_repo)

    assert admin.get(f"/api/repos/{rid}").json()["access_mode"] == "manual"
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 200
    # Chưa được cấp quyền thì không thấy repo (404), kể cả khi là developer.
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 404
    assert dev.get("/api/repos").json() == []

    # Cấp viewer: thấy repo nhưng developer một mình không đủ để quét lại.
    dev_id = dev.get("/api/me").json()["id"]
    assert admin.put(f"/api/repos/{rid}/access/{dev_id}",
                     json={"role": "viewer"}).status_code == 200
    assert len(dev.get("/api/repos").json()) == 1
    denied = dev.post(f"/api/repos/{rid}/scan")
    assert denied.status_code == 403 and "maintainer" in denied.json()["detail"]

    # maintainer thì quét được (vẫn theo khoảng chờ cho người không phải admin).
    assert admin.put(f"/api/repos/{rid}/access/{dev_id}",
                     json={"role": "maintainer"}).status_code == 200
    _age_scan(session, rid, 11)
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 200
    # read_only được cấp maintainer cũng quét được.
    assert viewer.post(f"/api/repos/{rid}/scan").status_code == 404
    assert admin.put(f"/api/repos/{rid}/access/{viewer_me['id']}",
                     json={"role": "maintainer"}).status_code == 200
    _age_scan(session, rid, 11)
    assert viewer.post(f"/api/repos/{rid}/scan").status_code == 200
