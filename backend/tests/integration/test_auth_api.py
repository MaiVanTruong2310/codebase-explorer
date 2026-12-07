"""API đăng ký, đăng nhập, phiên, lời mời, quản trị thành viên và quyền repo (cách A).

GitHub và Google được giả lập bằng httpx.MockTransport; test không gọi dịch vụ thật.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# TestClient của Starlette dùng httpx2 khi gói này có mặt (SDK mcp kéo theo), nên phản
# hồi của nó là httpx2.Response; httpx vẫn dùng cho MockTransport và URL.
import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from explorer.api.routers import auth as auth_router
from explorer.auth.github import GitHubOAuth
from explorer.auth.google import GoogleOAuth
from explorer.auth.sessions import COOKIE_NAME
from explorer.core.config import Settings, get_settings
from explorer.store.models import Tenant, TenantDomain, User

RepoWriter = Callable[[Path, dict[str, str]], Path]
PASSWORD = "mat-khau-du-dai-1"
ORIGIN = {"Origin": "http://localhost:5173"}


# Fixture `app_factory` và `no_fallback` nằm ở tests/conftest.py.


def register(c: TestClient, email: str = "admin@acme.vn", company: str = "Acme Việt Nam",
             accept_terms: bool = True, plan: str = "teams") -> dict[str, Any]:
    """Đăng ký như form thật (form bắt tick ô điều khoản nên mặc định gửi accept_terms).

    Workspace mới ở Starter chỉ có 1 seat (core/plans.py), nên mặc định chuyển sang Teams để
    các test mời thêm thành viên. Test về hạn mức seat truyền `plan="starter"`."""
    res = c.post("/api/auth/register", json={"company_name": company, "name": "Quản trị",
                                             "email": email, "password": PASSWORD,
                                             "accept_terms": accept_terms})
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    if plan != "starter":
        force_plan(c, plan)
        body = c.get("/api/me").json()
    return body


def force_plan(c: TestClient, plan: str) -> None:
    """Đặt gói của workspace đang chọn thẳng trong DB, bỏ qua bước thanh toán và duyệt.

    Chỉ để dựng dữ liệu cho test khác; luồng nâng gói thật (yêu cầu VietQR, Operator duyệt)
    được kiểm tra ở test_plan_requests_api.py."""
    me = c.get("/api/me").json()
    factory = c.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        tenant = db.get(Tenant, uuid.UUID(me["tenant_id"]))
        assert tenant is not None
        tenant.plan = plan
        if plan == "enterprise":
            # Công ty Enterprise thật có domain do Operator xác minh (api/routers/ops_companies);
            # dùng domain email của owner để test cấp tài khoản nhân viên cùng domain.
            domain = me["email"].rsplit("@", 1)[1]
            if db.get(TenantDomain, (tenant.id, domain)) is None:
                db.add(TenantDomain(tenant_id=tenant.id, domain=domain,
                                    verified_at=datetime.now(UTC), verified_by="operator"))
        db.commit()


def register_verified(c: TestClient, email: str, company: str = "Acme Việt Nam") -> None:
    """Đăng ký rồi bấm link xác minh trong thư (LogMailer giữ thư trong outbox)."""
    register(c, email=email, company=company)
    mailer = c.app.state.mailer  # type: ignore[attr-defined]
    text = [m for m in mailer.outbox if m.kind == "verify_email" and m.to == email][-1].text
    token = text.split("token=", 1)[1].split()[0]
    assert c.post("/api/auth/email/verify", json={"token": token}).status_code == 200


def provision_and_activate(admin: TestClient, member: TestClient, email: str,
                           role: str = "developer") -> dict[str, Any]:
    """Workspace Enterprise: admin cấp tài khoản, nhân viên đăng nhập bằng mật khẩu tạm rồi đổi
    mật khẩu (auth/provisioning.py)."""
    res = admin.post("/api/admin/members", json={"email": email, "role": role})
    assert res.status_code == 201, res.text
    temp = res.json()["temp_password"]
    assert member.post("/api/auth/login", json={"email": email,
                                                "password": temp}).status_code == 200
    changed = member.post("/api/me/password", json={"current_password": temp,
                                                    "new_password": PASSWORD})
    assert changed.status_code == 204, changed.text
    body: dict[str, Any] = member.get("/api/me").json()
    return body


def invite_and_accept(admin: TestClient, member: TestClient, email: str,
                      role: str = "developer") -> dict[str, Any]:
    """Đưa một người vào workspace của `admin`: lời mời (Teams...) hoặc cấp tài khoản
    (Enterprise, nơi lời mời bị tắt)."""
    if admin.get("/api/tenant/plan").json()["plan"] == "enterprise":
        return provision_and_activate(admin, member, email, role)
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
    assert me["auth"] == "session" and me["role"] == "owner"  # người tạo workspace là owner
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


def test_dev_fallback_is_off_on_public_deployment(
        app_factory: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch,
        session: Session) -> None:
    """Quên tắt DEV_AUTH_FALLBACK trên máy chủ công khai không được mở cửa vào tài khoản test."""
    from explorer.store.seed import ensure_dev_account
    ensure_dev_account(session)
    session.commit()
    c = app_factory()
    assert c.get("/api/me").status_code == 200  # máy cục bộ: vẫn dùng được
    settings = get_settings()
    monkeypatch.setattr(settings, "app_base_url", "https://app.example.com")
    monkeypatch.setattr(settings, "dev_auth_fallback", True)
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/repos").status_code == 401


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


def test_last_owner_and_deactivate(app_factory: Callable[[], TestClient],
                                   no_fallback: None) -> None:
    admin = app_factory()
    me = register(admin, plan="enterprise")  # khoá thành viên và vai trò admin chỉ có ở đây
    assert admin.patch(f"/api/admin/users/{me['id']}",
                       json={"role": "developer"}).status_code == 409
    assert admin.patch(f"/api/admin/users/{me['id']}",
                       json={"is_active": False}).status_code == 409
    assert admin.delete(f"/api/admin/users/{me['id']}").status_code == 409

    member = app_factory()
    dev = invite_and_accept(admin, member, "dev@acme.vn")
    assert member.get("/api/repos").status_code == 200
    res = admin.patch(f"/api/admin/users/{dev['id']}", json={"is_active": False})
    assert res.status_code == 200 and res.json()["is_active"] is False
    # Tài khoản công ty (managed) chỉ có một nơi dùng: khoá là khoá cả tài khoản, đăng xuất ngay.
    assert member.get("/api/me").status_code == 401
    assert member.post("/api/auth/login", json={"email": "dev@acme.vn",
                                                "password": PASSWORD}).status_code == 401

    promoted = admin.patch(f"/api/admin/users/{dev['id']}",
                           json={"role": "admin", "is_active": True})
    assert promoted.json()["role"] == "admin" and promoted.json()["is_active"] is True
    assert member.post("/api/auth/login", json={"email": "dev@acme.vn",
                                                "password": PASSWORD}).status_code == 200
    # Admin không đụng được owner, cũng không tự trao vai trò owner.
    assert member.patch(f"/api/admin/users/{me['id']}",
                        json={"role": "developer"}).status_code == 403
    assert member.patch(f"/api/admin/users/{dev['id']}",
                        json={"role": "owner"}).status_code == 403
    # Owner trao owner cho người khác, rồi mới tự hạ quyền được.
    assert admin.patch(f"/api/admin/users/{dev['id']}",
                       json={"role": "owner"}).status_code == 200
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
    # Developer được quét lại, nhưng repo vừa quét xong nên phải chờ (auth/rbac.py).
    assert member.post(f"/api/repos/{rid}/scan").status_code == 429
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


def github_flow(c: TestClient, code: str, **start: str) -> httpx2.Response:
    res = c.get("/api/auth/github/start", params=start)
    assert res.status_code == 302
    location = httpx.URL(res.headers["location"])
    assert location.host == "github.com"
    state = location.params["state"]
    return c.get("/api/auth/github/callback", params={"code": code, "state": state})


def _location(res: httpx2.Response) -> httpx.URL:
    assert res.status_code == 302, res.text
    return httpx.URL(res.headers["location"])


def test_github_signup_login_and_conflicts(app_factory: Callable[[], TestClient],
                                           github: FakeGitHub, no_fallback: None) -> None:
    github.add("c1", 1001, "an-dev", [("An@Example.com", True)])
    c = app_factory()
    loc = _location(github_flow(c, "c1"))
    assert loc.path == "/welcome"  # tài khoản mới phải hoàn tất hồ sơ trước
    me = c.get("/api/me").json()
    assert me["github_login"] == "an-dev" and me["has_password"] is False
    # Không tự tạo workspace: tài khoản mới chưa có vai trò, phải tự tạo workspace.
    assert me["role"] is None and me["tenant_id"] is None and me["email"] == "an@example.com"
    assert me["onboarding"] == "workspace"

    again = app_factory()
    _location(github_flow(again, "c1"))
    assert again.get("/api/me").json()["id"] == me["id"]  # cùng id GitHub, cùng user

    # Email GitHub trùng tài khoản mật khẩu đã xác minh: không tự liên kết. (Chưa xác minh
    # thì chủ thật nhận lại, xem test_github_owner_reclaims_unverified_squatted_account.)
    register_verified(app_factory(), email="trung@acme.vn")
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
    assert _location(github_flow(member, "right", invite=token)).path == "/welcome"
    me = member.get("/api/me").json()
    assert me["role"] == "developer" and me["tenant_id"] == admin.get("/api/me").json()[
        "tenant_id"]
    assert me["email"] == "dev@acme.vn" and me["github_login"] == "dev"


def test_github_owner_reclaims_unverified_squatted_account(
        app_factory: Callable[[], TestClient], github: FakeGitHub, no_fallback: None) -> None:
    """Kẻ xấu đăng ký trước bằng email của người khác (chưa xác minh). Chủ thật đăng nhập
    GitHub bằng email đó (GitHub đã xác minh) thì nhận lại tài khoản: mật khẩu của kẻ xấu bị
    xoá, phiên của kẻ xấu bị thu hồi."""
    squatter = app_factory()
    squat = register(squatter, email="chu-that@example.com", company="Chiếm chỗ")
    assert squat["email_verified"] is False

    github.add("own", 5001, "chu-that", [("chu-that@example.com", True)])
    owner = app_factory()
    assert _location(github_flow(owner, "own")).path == "/welcome"
    me = owner.get("/api/me").json()
    assert me["id"] == squat["id"] and me["email_verified"] is True
    assert me["has_password"] is False and me["github_login"] == "chu-that"
    assert squatter.get("/api/me").status_code == 401
    assert app_factory().post("/api/auth/login", json={
        "email": "chu-that@example.com", "password": PASSWORD}).status_code == 401

    # Tài khoản đã xác minh thì không tự liên kết (phải đăng nhập rồi liên kết).
    verified = app_factory()
    register(verified, email="da-xac-minh@example.com", company="Đã xác minh")
    mailer = verified.app.state.mailer  # type: ignore[attr-defined]
    link = [m for m in mailer.outbox if m.to == "da-xac-minh@example.com"][-1].text
    token = link.split("token=", 1)[1].split()[0]
    assert verified.post("/api/auth/email/verify", json={"token": token}).status_code == 200
    github.add("v", 5002, "khac", [("da-xac-minh@example.com", True)])
    loc = _location(github_flow(app_factory(), "v"))
    assert loc.path == "/login" and loc.params["error"] == "email_exists"


def test_github_link_and_unlink(app_factory: Callable[[], TestClient], github: FakeGitHub,
                                no_fallback: None) -> None:
    c = app_factory()
    register(c)
    github.add("l1", 3001, "admin-gh", [("ca-nhan@example.com", True)])
    loc = _location(github_flow(c, "l1", mode="link"))
    assert loc.path == "/profile" and loc.params["github"] == "linked"
    assert c.get("/api/me").json()["github_login"] == "admin-gh"

    other = app_factory()
    register(other, email="b@b.vn", company="Bê")
    loc = _location(github_flow(other, "l1", mode="link"))
    assert loc.params["error"] == "github_linked_elsewhere"

    assert c.delete("/api/me/identities/github").status_code == 204
    assert c.get("/api/me").json()["github_login"] is None

    # Chưa đăng nhập: bị chặn ngay ở bước start, không sang GitHub.
    anon = app_factory()
    res = anon.get("/api/auth/github/start", params={"mode": "link"})
    assert res.status_code == 302
    loc = _location(res)
    assert loc.path == "/login" and loc.params["error"] == "login_required"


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


def google_flow(c: TestClient, code: str, **start: str) -> httpx2.Response:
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
    assert _location(google_flow(c, "g1")).path == "/welcome"
    me = c.get("/api/me").json()
    assert me["google_email"] == "lan@gmail.com" and me["email"] == "lan@gmail.com"
    assert me["role"] is None and me["has_password"] is False and me["plan"] is None

    again = app_factory()
    _location(google_flow(again, "g1"))
    assert again.get("/api/me").json()["id"] == me["id"]  # cùng `sub`, cùng user

    # Email chưa xác minh trên Google thì không tạo tài khoản.
    google.add("g2", "sub-2", "chua@xacminh.vn", verified=False)
    loc = _location(google_flow(app_factory(), "g2"))
    assert loc.path == "/login" and loc.params["error"] == "google_no_verified_email"

    # Email trùng tài khoản mật khẩu đã xác minh: không tự liên kết.
    register_verified(app_factory(), email="trung@acme.vn")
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
    assert _location(google_flow(other, "k1")).path == "/welcome"
    assert other.get("/api/me").json()["id"] == me["id"]


def test_providers_reflect_configuration(app_factory: Callable[[], TestClient],
                                         google: FakeGoogle) -> None:
    c = app_factory()
    assert c.get("/api/auth/providers").json() == {"password": True, "github": False,
                                                   "google": True}
    c.app.dependency_overrides.clear()  # type: ignore[attr-defined]
    assert c.get("/api/auth/google/start").status_code == 404


# --- Hoàn tất hồ sơ sau lần đầu đăng nhập bằng GitHub/Google ---

def _db_user(session: Session, email: str) -> User:
    session.expire_all()
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def test_onboarding_after_github_signup(app_factory: Callable[[], TestClient],
                                        github: FakeGitHub, session: Session,
                                        no_fallback: None) -> None:
    github.add("o1", 4001, "an-dev", [("an@example.com", True)])
    c = app_factory()
    assert _location(github_flow(c, "o1")).path == "/welcome"
    me = c.get("/api/me").json()
    assert me["onboarding"] == "workspace" and me["tenant_name"] is None
    assert c.get("/api/repos").status_code == 409  # chưa có workspace
    assert c.get("/api/workspaces").json() == []
    assert _db_user(session, "an@example.com").terms_accepted_at is None

    body = {"name": "Nguyễn Văn An", "company_name": "Công ty Ánh Dương",
            "job_title": "  Backend Lead ", "accept_terms": False}
    res = c.post("/api/me/onboarding", json=body)
    assert res.status_code == 400  # chưa đồng ý điều khoản
    res = c.post("/api/me/onboarding", json={**body, "company_name": " a ",
                                              "accept_terms": True})
    assert res.status_code == 400  # tên workspace quá ngắn
    assert c.get("/api/me").json()["onboarding"] == "workspace"  # không lưu gì

    res = c.post("/api/me/onboarding", json={**body, "accept_terms": True})
    assert res.status_code == 200, res.text
    done = res.json()
    assert done["onboarding"] is None and done["name"] == "Nguyễn Văn An"
    assert done["tenant_name"] == "Công ty Ánh Dương"
    assert done["tenant_slug"] == "cong-ty-anh-duong" and done["job_title"] == "Backend Lead"
    assert done["role"] == "owner"
    assert c.get("/api/repos").status_code == 200  # phiên đã chuyển sang workspace mới
    assert _db_user(session, "an@example.com").terms_accepted_at is not None

    # Làm lần nữa thì 409. Đăng nhập lại vẫn về /welcome (trang tự chuyển vào console), và
    # /api/me không còn bước nào cần làm.
    assert c.post("/api/me/onboarding", json={**body, "accept_terms": True}).status_code == 409
    again = app_factory()
    assert _location(github_flow(again, "o1")).path == "/welcome"
    assert again.get("/api/me").json()["onboarding"] is None


def test_onboarding_invited_via_google_keeps_workspace(
        app_factory: Callable[[], TestClient], google: FakeGoogle, session: Session,
        no_fallback: None) -> None:
    admin = app_factory()
    register(admin)
    link = admin.post("/api/admin/invites", json={"email": "lan@gmail.com"}).json()["link"]
    google.add("i1", "sub-inv", "lan@gmail.com")
    member = app_factory()
    loc = _location(google_flow(member, "i1", invite=link.rsplit("/", 1)[1]))
    assert loc.path == "/welcome"
    assert member.get("/api/me").json()["onboarding"] == "profile"

    # Bước `profile` bỏ qua tên workspace, không đổi được tên workspace có sẵn.
    res = member.post("/api/me/onboarding", json={"name": "Trần Lan", "accept_terms": True,
                                                  "company_name": "Đổi tên"})
    assert res.status_code == 200, res.text
    assert res.json()["tenant_name"] == "Acme Việt Nam" and res.json()["onboarding"] is None
    assert _db_user(session, "lan@gmail.com").terms_accepted_at is not None


def test_password_accounts_skip_onboarding(app_factory: Callable[[], TestClient],
                                           session: Session) -> None:
    c = app_factory()
    res = c.post("/api/auth/register", json={"company_name": "Acme", "name": "Quản trị",
                                             "email": "terms@acme.vn", "password": PASSWORD,
                                             "accept_terms": True})
    assert res.status_code == 201, res.text
    assert res.json()["onboarding"] is None
    assert _db_user(session, "terms@acme.vn").terms_accepted_at is not None
    assert c.post("/api/me/onboarding",
                  json={"name": "X Y", "accept_terms": True}).status_code == 409
    old = app_factory()
    register(old, email="old@acme.vn", company="Old", accept_terms=False)
    assert _db_user(session, "old@acme.vn").terms_accepted_at is None
    # Thiếu đồng ý điều khoản thì lần đăng nhập nào cũng bị hỏi lại cho tới khi đồng ý.
    me = old.get("/api/me").json()
    assert me["onboarding"] == "profile" and me["profile_missing"] == ["terms"]


def test_missing_profile_info_is_asked_again_on_login(
        app_factory: Callable[[], TestClient], session: Session, no_fallback: None) -> None:
    """Tài khoản cũ thiếu họ tên hoặc chưa đồng ý điều khoản: đăng nhập bằng mật khẩu vẫn bị
    đưa về bước hoàn tất hồ sơ, và chỉ hết khi đã bổ sung đủ."""
    register(app_factory(), email="cu@acme.vn", company="Công ty Cũ")
    user = _db_user(session, "cu@acme.vn")
    user.name = "cu@acme.vn"  # giống tài khoản GitHub không có tên
    user.terms_accepted_at = None
    session.commit()

    c = app_factory()
    res = c.post("/api/auth/login", json={"email": "cu@acme.vn", "password": PASSWORD})
    assert res.status_code == 200, res.text
    assert res.json()["onboarding"] == "profile"
    assert res.json()["profile_missing"] == ["name", "terms"]
    assert res.json()["tenant_name"] == "Công ty Cũ"  # vẫn ở workspace cũ, không bắt tạo mới

    # Họ tên là email hoặc quá ngắn thì không được nhận.
    for bad in ("cu@acme.vn", "A"):
        res = c.post("/api/me/onboarding", json={"name": bad, "accept_terms": True})
        assert res.status_code == 400, bad
    res = c.post("/api/me/onboarding", json={"name": "Lê Văn Cũ", "accept_terms": True})
    assert res.status_code == 200, res.text
    assert res.json()["onboarding"] is None and res.json()["profile_missing"] == []
    assert res.json()["tenant_name"] == "Công ty Cũ"

    again = app_factory()
    res = again.post("/api/auth/login", json={"email": "cu@acme.vn", "password": PASSWORD})
    assert res.json()["onboarding"] is None


def test_accepting_a_revoked_invite_is_refused(app_factory: Callable[[], TestClient],
                                               no_fallback: None, session: Session) -> None:
    """Admin thu hồi lời mời giữa lúc `find_pending` đọc và lúc nhận: nhận phải khoá dòng và
    kiểm lại, không thêm người vào workspace."""
    from explorer.auth.accounts import AccountError
    from explorer.auth.invites import InviteGoneError, accept_invite, find_pending

    admin = app_factory()
    register(admin)
    created = admin.post("/api/admin/invites", json={"email": "dev@acme.vn"}).json()
    token = created["link"].rsplit("/", 1)[1]
    found = find_pending(session, token)
    assert found is not None
    inv, _tenant = found  # đã đọc lúc còn hiệu lực
    assert admin.delete(f"/api/admin/invites/{created['id']}").status_code == 204
    with pytest.raises(InviteGoneError, match="không còn hiệu lực") as caught:
        accept_invite(session, inv, name="Dev", password=PASSWORD)
    assert isinstance(caught.value, AccountError)  # các nơi bắt AccountError vẫn bắt được
    session.rollback()



def test_password_change_is_rate_limited(app_factory: Callable[[], TestClient],
                                         no_fallback: None,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Giữ phiên đánh cắp không dò được mật khẩu hiện tại bằng cách gọi đổi mật khẩu liên tục."""
    c = app_factory()
    register(c)
    monkeypatch.setattr(c.app.state.login_limiter, "_max", 3)  # type: ignore[attr-defined]
    for _ in range(3):
        bad = c.post("/api/me/password", json={"current_password": "sai-mat-khau-1",
                                               "new_password": "mat-khau-moi-123"})
        assert bad.status_code == 400
    blocked = c.post("/api/me/password", json={"current_password": PASSWORD,
                                               "new_password": "mat-khau-moi-123"})
    assert blocked.status_code == 429
