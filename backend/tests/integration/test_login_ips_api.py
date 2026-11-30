"""IP đăng nhập: tài khoản cá nhân tự ẩn/hiện, thành viên công ty chỉ thấy phần đuôi, owner/
admin công ty xem IP đầy đủ theo từng người nhưng chỉ IP dùng trong workspace của mình
(auth/login_ips.py, api/routers/me.py, api/routers/admin_users.py)."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, register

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
    res = owner.post("/api/admin/invites", json={"email": email, "role": role})
    assert res.status_code == 201, res.text
    token = res.json()["link"].rsplit("/", 1)[1]
    res = member.post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 201, res.text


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
    register(owner, email="owner@acme.vn")  # gói Teams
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


def test_admin_only_sees_ips_used_in_own_workspace(client_at: ClientAt, no_fallback: None) -> None:
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn")
    member = client_at(MEMBER_IP)
    _invite(owner, member, "dev@acme.vn", "developer")

    # Ở văn phòng, developer xem repo của Acme: IP văn phòng được ghi cho Acme.
    assert member.get("/api/repos").status_code == 200

    # Cùng phiên, mở app ở nhà (phiên vẫn đang chọn Acme) rồi chuyển ngay sang workspace
    # riêng: các request cấp tài khoản không dùng dữ liệu Acme nên IP ở nhà không bị ghi.
    home = client_at(MEMBER_HOME_IP)
    home.cookies.set(COOKIE_NAME, member.cookies[COOKIE_NAME])
    assert home.get("/api/me").json()["tenant_name"] == "Acme Việt Nam"
    created = home.post("/api/workspaces", json={"name": "Việc riêng"})
    assert created.status_code in (200, 201), created.text
    assert home.get("/api/me").json()["tenant_name"] == "Việc riêng"
    assert home.get("/api/repos").status_code == 200  # repo của workspace riêng

    data = owner.get("/api/admin/login-ips").json()
    dev = next(m for m in data["members"] if m["user"]["email"] == "dev@acme.vn")
    assert [i["ip"] for i in dev["items"]] == [MEMBER_IP]

    # Chuyển lại Acme và xem repo từ nhà: lúc này IP ở nhà là IP làm việc cho Acme.
    acme = next(w for w in home.get("/api/workspaces").json() if w["name"] == "Acme Việt Nam")
    assert home.post(f"/api/workspaces/{acme['id']}/switch").status_code == 200
    assert home.get("/api/repos").status_code == 200
    data = owner.get("/api/admin/login-ips").json()
    dev = next(m for m in data["members"] if m["user"]["email"] == "dev@acme.vn")
    assert sorted(i["ip"] for i in dev["items"]) == sorted([MEMBER_IP, MEMBER_HOME_IP])


def test_admin_cannot_see_owner_ips(client_at: ClientAt, no_fallback: None) -> None:
    owner = client_at(OWNER_IP)
    register(owner, email="owner@acme.vn")
    admin = client_at(MEMBER_IP)
    _invite(owner, admin, "admin@acme.vn", "admin")

    data = admin.get("/api/admin/login-ips").json()
    emails = {m["user"]["email"] for m in data["members"]}
    assert emails == {"admin@acme.vn"} and data["hidden_owners"] == 1
