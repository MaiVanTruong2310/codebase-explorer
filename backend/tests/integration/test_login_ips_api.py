"""IP đăng nhập: tài khoản cá nhân tự ẩn/hiện, thành viên công ty chỉ thấy phần đuôi, owner/
admin công ty xem IP đầy đủ theo từng người nhưng chỉ IP dùng trong workspace của mình
(auth/login_ips.py, api/routers/me.py, api/routers/admin_users.py)."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import invite_and_accept, register

from explorer.auth.sessions import COOKIE_NAME
from explorer.store.models import AuditEvent, LoginIp

ClientAt = Callable[[str], TestClient]

OWNER_IP = "203.0.113.7"
MEMBER_IP = "198.51.100.23"
MEMBER_HOME_IP = "192.0.2.99"


@pytest.fixture()
def client_at(app_factory: Callable[[], TestClient]) -> Iterator[ClientAt]:
    """Client (trình duyệt riêng) gửi request từ một IP cho trước."""
    app = app_factory().app
    clients: list[TestClient] = []

    def make(ip: str) -> TestClient:
        c = TestClient(app, follow_redirects=False, client=(ip, 50000))
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


def _invite(owner: TestClient, member: TestClient, email: str, role: str) -> None:
    """Đưa `member` vào workspace của `owner`: cấp tài khoản (Enterprise) hoặc lời mời (Teams)."""
    invite_and_accept(owner, member, email, role)


def test_personal_account_hides_and_shows_own_ip(client_at: ClientAt, no_fallback: None,
                                                 session: Session) -> None:
    c = client_at(OWNER_IP)
    register(c, email="solo@ca-nhan.vn", company="Cá nhân", plan="starter")

    body = c.get("/api/me/login-ips").json()
    assert body["view"] == "hidden" and body["can_toggle"] is True
    assert [s["ip"] for s in body["sessions"]] == [None]  # mặc định ẩn: không gửi IP

    shown = c.put("/api/me/login-ips", json={"show": True}).json()
    assert shown["view"] == "full"
    assert shown["sessions"][0]["ip"] == OWNER_IP
    assert shown["sessions"][0]["login_ip"] == OWNER_IP
    assert c.get("/api/me/sessions").json()[0]["ip"] == OWNER_IP

    hidden = c.put("/api/me/login-ips", json={"show": False}).json()
    assert hidden["sessions"][0]["ip"] is None
    assert c.get("/api/me/sessions").json()[0]["ip"] is None

    # Workspace cá nhân không ghi bảng login_ips và không có trang IP thành viên.
    assert session.scalars(select(LoginIp)).all() == []
    res = c.get("/api/admin/login-ips")
    assert res.status_code == 403 and res.json()["detail"] == "company_plan_required"


def test_company_member_sees_tail_admin_sees_full(client_at: ClientAt, no_fallback: None,
                                                  session: Session) -> None:
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn", plan="enterprise")  # workspace công ty
    member = client_at(MEMBER_IP)
    _invite(owner, member, "dev@acme.vn", "developer")

    mine = member.get("/api/me/login-ips").json()
    assert mine["view"] == "masked" and mine["can_toggle"] is False
    assert mine["sessions"][0]["ip"] == "*.*.*.23"
    assert member.get("/api/me/sessions").json()[0]["ip"] == "*.*.*.23"
    res = member.put("/api/me/login-ips", json={"show": True})
    assert res.status_code == 409 and res.json()["detail"] == "company_managed"

    # Developer không mở được trang IP thành viên.
    assert member.get("/api/admin/login-ips").status_code == 403

    data = owner.get("/api/admin/login-ips").json()
    by_email = {m["user"]["email"]: m for m in data["members"]}
    assert [i["ip"] for i in by_email["dev@acme.vn"]["items"]] == [MEMBER_IP]
    assert by_email["dev@acme.vn"]["items"][0]["session_active"] is True
    assert data["hidden_owners"] == 0

    # Mỗi lần xem được ghi vào nhật ký của workspace.
    viewed = session.scalars(select(AuditEvent)
                             .where(AuditEvent.action == "member.login_ips_viewed")).all()
    assert len(viewed) == 1 and viewed[0].ip == OWNER_IP


def test_admin_sees_every_ip_used_for_company_work(client_at: ClientAt,
                                                   no_fallback: None) -> None:
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn", plan="enterprise")
    member = client_at(MEMBER_IP)
    _invite(owner, member, "dev@acme.vn", "developer")

    # Ở văn phòng, developer xem repo của Acme: IP văn phòng được ghi cho Acme.
    assert member.get("/api/repos").status_code == 200

    # Tài khoản công ty không có workspace riêng để "trốn" sang: tạo workspace bị chặn, nên mọi
    # request dùng dữ liệu công ty từ nhà đều là IP làm việc cho Acme.
    home = client_at(MEMBER_HOME_IP)
    home.cookies.set(COOKIE_NAME, member.cookies[COOKIE_NAME])
    assert home.post("/api/workspaces", json={"name": "Việc riêng"}).status_code == 400
    data = owner.get("/api/admin/login-ips").json()
    dev = next(m for m in data["members"] if m["user"]["email"] == "dev@acme.vn")
    assert [i["ip"] for i in dev["items"]] == [MEMBER_IP]  # request cấp tài khoản không ghi

    assert home.get("/api/repos").status_code == 200
    data = owner.get("/api/admin/login-ips").json()
    dev = next(m for m in data["members"] if m["user"]["email"] == "dev@acme.vn")
    assert sorted(i["ip"] for i in dev["items"]) == sorted([MEMBER_IP, MEMBER_HOME_IP])


def test_teams_workspace_records_and_shows_no_ips(client_at: ClientAt, no_fallback: None,
                                                  session: Session) -> None:
    """Teams là nhóm hợp tác kiểu Google Family: không ghi IP, chủ nhà không xem được IP của
    thành viên, kể cả trong nhật ký hoạt động."""
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn")  # gói Teams
    member = client_at(MEMBER_IP)
    _invite(owner, member, "dev@acme.vn", "developer")
    assert member.get("/api/repos").status_code == 200

    assert session.scalars(select(LoginIp)).all() == []
    res = owner.get("/api/admin/login-ips")
    assert res.status_code == 403 and res.json()["detail"] == "company_plan_required"
    # Thành viên Teams tự quyết hiện hay ẩn IP của mình như tài khoản cá nhân.
    mine = member.get("/api/me/login-ips").json()
    assert mine["view"] == "hidden" and mine["can_toggle"] is True
    events = owner.get("/api/admin/audit").json()["items"]
    assert events and all(e["ip"] is None for e in events)


def test_admin_cannot_see_owner_ips(client_at: ClientAt, no_fallback: None) -> None:
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn", plan="enterprise")
    admin = client_at(MEMBER_IP)
    _invite(owner, admin, "admin@acme.vn", "admin")

    data = admin.get("/api/admin/login-ips").json()
    emails = {m["user"]["email"] for m in data["members"]}
    assert emails == {"admin@acme.vn"} and data["hidden_owners"] == 1
