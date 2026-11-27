"""API đăng ký, đăng nhập, phiên, lời mời, quản trị thành viên và quyền repo (cách A).

GitHub và Google được giả lập bằng httpx.MockTransport; test không gọi dịch vụ thật.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.api.routers import auth as auth_router
from explorer.auth.github import GitHubOAuth
from explorer.auth.google import GoogleOAuth
from explorer.auth.sessions import COOKIE_NAME
from explorer.core.config import Settings, get_settings
from explorer.store.db import make_session_factory

RepoWriter = Callable[[Path, dict[str, str]], Path]
PASSWORD = "mat-khau-du-dai-1"
ORIGIN = {"Origin": "http://localhost:5173"}


@pytest.fixture()
def app_factory(engine: Engine, session: Session) -> Iterator[Callable[[], TestClient]]:
    """Mỗi lần gọi tạo một client riêng (một trình duyệt riêng, kho cookie riêng)."""
    app = create_app(make_session_factory(engine))
    clients: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app, follow_redirects=False)
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture()
def no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "dev_auth_fallback", False)


def register(c: TestClient, email: str = "admin@acme.vn",
             company: str = "Acme Việt Nam") -> dict[str, Any]:
    res = c.post("/api/auth/register", json={"company_name": company, "name": "Quản trị",
                                             "email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    return body


def invite_and_accept(admin: TestClient, member: TestClient, email: str,
                      role: str = "developer") -> dict[str, Any]:
    res = admin.post("/api/admin/invites", json={"email": email, "role": role})
    assert res.status_code == 201, res.text
    token = res.json()["link"].rsplit("/", 1)[1]
    res = member.post(f"/api/invites/{token}/accept", json={"password": PASSWORD})
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    return body


def test_register_login_logout(app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    me = register(c, email="Admin@Acme.VN")
    assert me["auth"] == "session" and me["role"] == "admin"
    assert me["email"] == "admin@acme.vn" and me["tenant_name"] == "Acme Việt Nam"
    assert me["tenant_slug"] == "acme-viet-nam" and me["has_password"] is True
    assert c.cookies.get(COOKIE_NAME)
    assert c.get("/api/me").json()["id"] == me["id"]

    other = app_factory()
    dup = other.post("/api/auth/register", json={"company_name": "B", "name": "x",
                                                 "email": "admin@acme.vn", "password": PASSWORD})
    assert dup.status_code == 409
    weak = other.post("/api/auth/register", json={"company_name": "B", "name": "x",
                                                  "email": "b@b.vn", "password": "ngan"})
    assert weak.status_code == 400

    assert other.post("/api/auth/login", json={"email": "admin@acme.vn",
                                               "password": "sai-mat-khau"}).status_code == 401
    assert other.post("/api/auth/login", json={"email": "ai@khong.co",
                                               "password": PASSWORD}).status_code == 401
    ok = other.post("/api/auth/login", json={"email": "ADMIN@acme.vn", "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["id"] == me["id"]

    old = c.cookies.get(COOKIE_NAME)
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/me").status_code == 401
    stale = app_factory()
    res = stale.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}={old}"})
    assert res.status_code == 401  # phiên đã thu hồi, không dùng lại được
    assert other.get("/api/me").status_code == 200  # phiên khác không bị ảnh hưởng


def test_without_cookie(app_factory: Callable[[], TestClient],
                        monkeypatch: pytest.MonkeyPatch, session: Session) -> None:
    from explorer.store.seed import ensure_dev_account
    ensure_dev_account(session)
    session.commit()
    c = app_factory()
    assert c.get("/api/me").json()["auth"] == "test-account"
    monkeypatch.setattr(get_settings(), "dev_auth_fallback", False)
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/repos").status_code == 401
    monkeypatch.setattr(get_settings(), "dev_auth_fallback", True)
    res = c.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}=token-bia"})
    assert res.status_code == 401  # cookie sai không lùi về tài khoản test


def test_login_rate_limit(app_factory: Callable[[], TestClient], no_fallback: None,
                          monkeypatch: pytest.MonkeyPatch) -> None:
    c = app_factory()
    register(c)
    limiter = c.app.state.login_limiter  # type: ignore[attr-defined]
    monkeypatch.setattr(limiter, "_max", 3)
    bad = {"email": "admin@acme.vn", "password": "sai-mat-khau"}
    codes = [c.post("/api/auth/login", json=bad).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    good = c.post("/api/auth/login", json={"email": "admin@acme.vn", "password": PASSWORD})
    assert good.status_code == 429  # đang bị chặn thì mật khẩu đúng cũng phải chờ


def test_csrf_origin(app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    register(c)
    evil = c.post("/api/admin/invites", json={"email": "x@y.vn"},
                  headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    ok = c.post("/api/admin/invites", json={"email": "x@y.vn"}, headers=ORIGIN)
    assert ok.status_code == 201


def test_invite_flow_and_roles(app_factory: Callable[[], TestClient], no_fallback: None,
                               tmp_path: Path, write_repo: RepoWriter) -> None:
    admin = app_factory()
    register(admin)
    res = admin.post("/api/admin/invites", json={"email": "Dev@Acme.vn", "role": "developer",
                                                 "name": "Lập trình viên"})
    assert res.status_code == 201
    created = res.json()
    assert created["status"] == "pending" and created["email"] == "dev@acme.vn"
    assert created["link"].startswith("http://localhost:5173/invite/")
    token = created["link"].rsplit("/", 1)[1]
    assert "link" not in admin.get("/api/admin/invites").json()[0]  # link chỉ trả một lần

    member = app_factory()
    preview = member.get(f"/api/invites/{token}").json()
    assert preview["tenant_name"] == "Acme Việt Nam" and preview["role"] == "developer"
    me = member.post(f"/api/invites/{token}/accept", json={"password": PASSWORD}).json()
    assert me["role"] == "developer" and me["name"] == "Lập trình viên"
    assert me["tenant_id"] == admin.get("/api/me").json()["tenant_id"]
    assert member.get(f"/api/invites/{token}").status_code == 404  # đã dùng
    assert admin.post("/api/admin/invites",
                      json={"email": "dev@acme.vn"}).status_code == 409  # đã có tài khoản

    # Developer không làm được việc của admin.
    assert member.get("/api/admin/users").status_code == 403
    assert member.post("/api/admin/invites", json={"email": "z@z.vn"}).status_code == 403
    root = write_repo(tmp_path / "demo", {"a.py": "def f():\n    pass\n"})
    assert member.post("/api/repos", json={"path": str(root)}).status_code == 403
    assert admin.post("/api/repos", json={"path": str(root)}).status_code == 201

    emails = [u["email"] for u in admin.get("/api/admin/users").json()]
    assert emails == ["admin@acme.vn", "dev@acme.vn"]


def test_invite_reissue_and_revoke(app_factory: Callable[[], TestClient],
                                   no_fallback: None) -> None:
    admin = app_factory()
    register(admin)
    first = admin.post("/api/admin/invites", json={"email": "a@acme.vn"}).json()
    second = admin.post("/api/admin/invites", json={"email": "a@acme.vn"}).json()
    member = app_factory()
    assert member.get(f"/api/invites/{first['link'].rsplit('/', 1)[1]}").status_code == 404
    token = second["link"].rsplit("/", 1)[1]
    assert member.get(f"/api/invites/{token}").status_code == 200
    assert admin.delete(f"/api/admin/invites/{second['id']}").status_code == 204
    assert member.get(f"/api/invites/{token}").status_code == 404
    statuses = sorted(i["status"] for i in admin.get("/api/admin/invites").json())
    assert statuses == ["revoked", "revoked"]


def test_last_admin_and_deactivate(app_factory: Callable[[], TestClient],
                                   no_fallback: None) -> None:
    admin = app_factory()
    me = register(admin)
    assert admin.patch(f"/api/admin/users/{me['id']}",
                       json={"role": "developer"}).status_code == 409
    assert admin.patch(f"/api/admin/users/{me['id']}",
                       json={"is_active": False}).status_code == 409

    member = app_factory()
    dev = invite_and_accept(admin, member, "dev@acme.vn")
    assert member.get("/api/me").status_code == 200
    res = admin.patch(f"/api/admin/users/{dev['id']}", json={"is_active": False})
    assert res.status_code == 200 and res.json()["is_active"] is False
    assert member.get("/api/me").status_code == 401  # phiên bị thu hồi ngay
    assert member.post("/api/auth/login", json={"email": "dev@acme.vn",
                                                "password": PASSWORD}).status_code == 401

    promoted = admin.patch(f"/api/admin/users/{dev['id']}",
                           json={"role": "admin", "is_active": True})
    assert promoted.json()["role"] == "admin"
    # Đã có hai admin, giờ hạ quyền một người được.
    assert admin.patch(f"/api/admin/users/{me['id']}",
                       json={"role": "developer"}).status_code == 200


def test_sessions_and_password_change(app_factory: Callable[[], TestClient],
                                      no_fallback: None) -> None:
    a = app_factory()
    register(a)
    b = app_factory()
    b.post("/api/auth/login", json={"email": "admin@acme.vn", "password": PASSWORD})
    sessions = a.get("/api/me/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1

    bad = a.post("/api/me/password", json={"current_password": "sai-mat-khau",
                                           "new_password": "mat-khau-moi-123"})
    assert bad.status_code == 400
    ok = a.post("/api/me/password", json={"current_password": PASSWORD,
                                          "new_password": "mat-khau-moi-123"})
    assert ok.status_code == 204
    assert a.get("/api/me").status_code == 200
    assert b.get("/api/me").status_code == 401  # phiên khác bị thu hồi khi đổi mật khẩu
    assert len(a.get("/api/me/sessions").json()) == 1

    c = app_factory()
    c.post("/api/auth/login", json={"email": "admin@acme.vn", "password": "mat-khau-moi-123"})
    other_id = next(s["id"] for s in a.get("/api/me/sessions").json() if not s["current"])
    assert a.delete(f"/api/me/sessions/{other_id}").status_code == 204
    assert c.get("/api/me").status_code == 401
    assert a.delete(f"/api/me/sessions/{other_id}").status_code == 404


def test_profile_update(app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    register(c)
    me = c.patch("/api/me", json={"name": "Nguyễn Văn A", "job_title": "Tech lead"}).json()
    assert me["name"] == "Nguyễn Văn A" and me["job_title"] == "Tech lead"
    me = c.patch("/api/me", json={"job_title": None}).json()
    assert me["job_title"] is None and me["name"] == "Nguyễn Văn A"


def test_repo_access_modes(app_factory: Callable[[], TestClient], no_fallback: None,
                           tmp_path: Path, write_repo: RepoWriter) -> None:
    admin = app_factory()
    register(admin)
    member = app_factory()
    dev = invite_and_accept(admin, member, "dev@acme.vn")
    root = write_repo(tmp_path / "secret", {"a.py": "def f():\n    pass\n"})
    repo = admin.post("/api/repos", json={"path": str(root)}).json()
    rid = repo["id"]
    assert repo["access_mode"] == "tenant"
    assert [r["id"] for r in member.get("/api/repos").json()] == [rid]

    assert admin.patch(f"/api/repos/{rid}", json={"access_mode": "manual"}).status_code == 200
    assert member.get("/api/repos").json() == []
    assert member.get(f"/api/repos/{rid}").status_code == 404
    assert member.get(f"/api/repos/{rid}/tree").status_code == 404
    assert member.patch(f"/api/repos/{rid}", json={"access_mode": "tenant"}).status_code == 404

    grant = admin.put(f"/api/repos/{rid}/access/{dev['id']}", json={"role": "viewer"})
    assert grant.status_code == 200 and grant.json()["source"] == "manual"
    assert member.get(f"/api/repos/{rid}/tree").status_code == 200
    assert member.post(f"/api/repos/{rid}/scan").status_code == 403  # xem được, quét không
    assert [a["user_id"] for a in admin.get(f"/api/repos/{rid}/access").json()] == [dev["id"]]
    assert member.get(f"/api/repos/{rid}/access").status_code == 403

    assert admin.delete(f"/api/repos/{rid}/access/{dev['id']}").status_code == 204
    assert member.get(f"/api/repos/{rid}").status_code == 404
    # Chế độ github chưa làm (cách C) nên API không nhận.
    assert admin.patch(f"/api/repos/{rid}", json={"access_mode": "github"}).status_code == 422


# --- GitHub ---

class FakeGitHub:
    """Giả lập GitHub: mỗi `code` ứng với một tài khoản."""

    def __init__(self) -> None:
        self.accounts: dict[str, dict[str, Any]] = {}

    def add(self, code: str, gid: int, login: str, emails: list[tuple[str, bool]]) -> None:
        self.accounts[code] = {"id": gid, "login": login, "emails": emails}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            code = dict(httpx.QueryParams(request.content.decode()))["code"]
            if code not in self.accounts:
                return httpx.Response(200, json={"error": "bad_verification_code"})
            return httpx.Response(200, json={"access_token": f"tok-{code}"})
        code = request.headers["authorization"].removeprefix("Bearer tok-")
        acc = self.accounts[code]
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": acc["id"], "login": acc["login"],
                                             "name": acc["login"]})
        return httpx.Response(200, json=[{"email": e, "verified": v, "primary": i == 0}
                                         for i, (e, v) in enumerate(acc["emails"])])


@pytest.fixture()
def github(app_factory: Callable[[], TestClient]) -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    settings = Settings(github_client_id="cid", github_client_secret=SecretStr("csecret"))
    gh = GitHubOAuth(settings, transport=httpx.MockTransport(fake.handler))
    app: Any = app_factory().app
    app.dependency_overrides[auth_router.get_github] = lambda: gh
    yield fake
    app.dependency_overrides.clear()


def github_flow(c: TestClient, code: str, **start: str) -> httpx.Response:
    res = c.get("/api/auth/github/start", params=start)
    assert res.status_code == 302
    location = httpx.URL(res.headers["location"])
    assert location.host == "github.com"
    state = location.params["state"]
    return c.get("/api/auth/github/callback", params={"code": code, "state": state})


def _location(res: httpx.Response) -> httpx.URL:
    assert res.status_code == 302, res.text
    return httpx.URL(res.headers["location"])


def test_github_signup_login_and_conflicts(app_factory: Callable[[], TestClient],
                                           github: FakeGitHub, no_fallback: None) -> None:
    github.add("c1", 1001, "an-dev", [("An@Example.com", True)])
    c = app_factory()
    loc = _location(github_flow(c, "c1"))
    assert loc.path == "/app"
    me = c.get("/api/me").json()
    assert me["github_login"] == "an-dev" and me["has_password"] is False
    assert me["role"] == "admin" and me["email"] == "an@example.com"

    again = app_factory()
    _location(github_flow(again, "c1"))
    assert again.get("/api/me").json()["id"] == me["id"]  # cùng id GitHub, cùng user

    # Email GitHub trùng tài khoản mật khẩu đã có: không tự liên kết.
    register(app_factory(), email="trung@acme.vn")
    github.add("c2", 1002, "trung", [("trung@acme.vn", True)])
    loc = _location(github_flow(app_factory(), "c2"))
    assert loc.path == "/login" and loc.params["error"] == "email_exists"

    github.add("c3", 1003, "noemail", [("chua@xac.minh", False)])
    loc = _location(github_flow(app_factory(), "c3"))
    assert loc.params["error"] == "github_no_verified_email"

    bad = app_factory()
    bad.get("/api/auth/github/start")
    loc = _location(bad.get("/api/auth/github/callback", params={"code": "c1", "state": "x"}))
    assert loc.params["error"] == "github_state"
    assert bad.get("/api/me").status_code == 401

    # Tài khoản chỉ đăng nhập bằng GitHub (không có mật khẩu) thì không gỡ GitHub được.
    assert c.delete("/api/me/identities/github").status_code == 409


def test_github_invite_requires_matching_email(app_factory: Callable[[], TestClient],
                                               github: FakeGitHub, no_fallback: None) -> None:
    admin = app_factory()
    register(admin)
    link = admin.post("/api/admin/invites", json={"email": "dev@acme.vn"}).json()["link"]
    token = link.rsplit("/", 1)[1]

    github.add("wrong", 2001, "nguoi-la", [("khac@example.com", True)])
    loc = _location(github_flow(app_factory(), "wrong", invite=token))
    assert loc.params["error"] == "invite_email_mismatch"

    github.add("right", 2002, "dev", [("ca-nhan@example.com", True), ("dev@acme.vn", True)])
    member = app_factory()
    assert _location(github_flow(member, "right", invite=token)).path == "/app"
    me = member.get("/api/me").json()
    assert me["role"] == "developer" and me["tenant_id"] == admin.get("/api/me").json()[
        "tenant_id"]
    assert me["email"] == "dev@acme.vn" and me["github_login"] == "dev"


def test_github_link_and_unlink(app_factory: Callable[[], TestClient], github: FakeGitHub,
                                no_fallback: None) -> None:
    c = app_factory()
    register(c)
    github.add("l1", 3001, "admin-gh", [("ca-nhan@example.com", True)])
    loc = _location(github_flow(c, "l1", mode="link"))
    assert loc.path == "/profile" and loc.params["github"] == "linked"
    assert c.get("/api/me").json()["github_login"] == "admin-gh"

    other = app_factory()
    register(other, email="b@b.vn", company="B")
    loc = _location(github_flow(other, "l1", mode="link"))
    assert loc.params["error"] == "github_linked_elsewhere"

    assert c.delete("/api/me/identities/github").status_code == 204
    assert c.get("/api/me").json()["github_login"] is None

    anon = app_factory()
    loc = _location(github_flow(anon, "l1", mode="link"))
    assert loc.params["error"] == "login_required"


def test_github_disabled_returns_404(app_factory: Callable[[], TestClient]) -> None:
    c = app_factory()
    assert c.get("/api/auth/github/start").status_code == 404


# --- Google ---

class FakeGoogle:
    """Giả lập Google (token + userinfo OpenID Connect): mỗi `code` ứng với một tài khoản."""

    def __init__(self) -> None:
        self.accounts: dict[str, dict[str, Any]] = {}

    def add(self, code: str, sub: str, email: str, verified: bool = True) -> None:
        self.accounts[code] = {"sub": sub, "email": email, "email_verified": verified,
                               "name": email.split("@")[0]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            form = dict(httpx.QueryParams(request.content.decode()))
            assert form["grant_type"] == "authorization_code" and form["code_verifier"]
            if form["code"] not in self.accounts:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"tok-{form['code']}"})
        code = request.headers["authorization"].removeprefix("Bearer tok-")
        return httpx.Response(200, json=self.accounts[code])


@pytest.fixture()
def google(app_factory: Callable[[], TestClient]) -> Iterator[FakeGoogle]:
    fake = FakeGoogle()
    settings = Settings(google_client_id="gid", google_client_secret=SecretStr("gsecret"))
    client = GoogleOAuth(settings, transport=httpx.MockTransport(fake.handler))
    app: Any = app_factory().app
    app.dependency_overrides[auth_router.get_google] = lambda: client
    yield fake
    app.dependency_overrides.clear()


def google_flow(c: TestClient, code: str, **start: str) -> httpx.Response:
    res = c.get("/api/auth/google/start", params=start)
    assert res.status_code == 302
    location = httpx.URL(res.headers["location"])
    assert location.host == "accounts.google.com"
    assert location.params["code_challenge_method"] == "S256"
    assert "openid" in location.params["scope"]
    return c.get("/api/auth/google/callback",
                 params={"code": code, "state": location.params["state"]})


def test_google_signup_login_and_rules(app_factory: Callable[[], TestClient],
                                       google: FakeGoogle, no_fallback: None) -> None:
    google.add("g1", "sub-1", "Lan@Gmail.com")
    c = app_factory()
    assert _location(google_flow(c, "g1")).path == "/app"
    me = c.get("/api/me").json()
    assert me["google_email"] == "lan@gmail.com" and me["email"] == "lan@gmail.com"
    assert me["role"] == "admin" and me["has_password"] is False and me["plan"] == "starter"

    again = app_factory()
    _location(google_flow(again, "g1"))
    assert again.get("/api/me").json()["id"] == me["id"]  # cùng `sub`, cùng user

    # Email chưa xác minh trên Google thì không tạo tài khoản.
    google.add("g2", "sub-2", "chua@xacminh.vn", verified=False)
    loc = _location(google_flow(app_factory(), "g2"))
    assert loc.path == "/login" and loc.params["error"] == "google_no_verified_email"

    # Email trùng tài khoản mật khẩu đã có: không tự liên kết.
    register(app_factory(), email="trung@acme.vn")
    google.add("g3", "sub-3", "trung@acme.vn")
    assert _location(google_flow(app_factory(), "g3")).params["error"] == "email_exists"

    # Google từ chối mã, hoặc state sai.
    assert _location(google_flow(app_factory(), "khong-co")).params["error"] == "google_failed"
    bad = app_factory()
    bad.get("/api/auth/google/start")
    loc = _location(bad.get("/api/auth/google/callback", params={"code": "g1", "state": "x"}))
    assert loc.params["error"] == "google_state"

    # Chỉ có Google, không mật khẩu: không gỡ được cách đăng nhập cuối cùng.
    assert c.delete("/api/me/identities/google").status_code == 409


def test_google_link_alongside_github(app_factory: Callable[[], TestClient],
                                      github: FakeGitHub, google: FakeGoogle,
                                      no_fallback: None) -> None:
    github.add("h1", 5001, "chi-gh", [("chi@example.com", True)])
    c = app_factory()
    _location(github_flow(c, "h1"))
    google.add("k1", "sub-k1", "chi.ca.nhan@gmail.com")
    loc = _location(google_flow(c, "k1", mode="link"))
    assert loc.path == "/profile" and loc.params["google"] == "linked"
    me = c.get("/api/me").json()
    assert me["github_login"] == "chi-gh" and me["google_email"] == "chi.ca.nhan@gmail.com"

    # Còn Google nên gỡ được GitHub; sau đó Google là cách cuối cùng.
    assert c.delete("/api/me/identities/github").status_code == 204
    assert c.delete("/api/me/identities/google").status_code == 409
    other = app_factory()
    assert _location(google_flow(other, "k1")).path == "/app"
    assert other.get("/api/me").json()["id"] == me["id"]


def test_providers_reflect_configuration(app_factory: Callable[[], TestClient],
                                         google: FakeGoogle) -> None:
    c = app_factory()
    assert c.get("/api/auth/providers").json() == {"password": True, "github": False,
                                                   "google": True}
    c.app.dependency_overrides.clear()  # type: ignore[attr-defined]
    assert c.get("/api/auth/google/start").status_code == 404
