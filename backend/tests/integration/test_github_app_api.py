"""Kết nối GitHub App với workspace, danh sách repo, thêm repo private, gỡ kết nối, webhook.

GitHub (OAuth và App) được giả lập; test không gọi dịch vụ thật. Quét repo thay
`fetch_snapshot` bằng thư mục cục bộ để kiểm token được truyền khi tải repo private.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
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
from test_auth_api import FakeGitHub, github_flow, invite_and_accept, register

from explorer.api import code_source
from explorer.api.routers import auth as auth_router
from explorer.auth.github import GitHubOAuth
from explorer.core.config import Settings, get_settings
from explorer.github import app_auth
from explorer.github.app_auth import (
    GitHubAppError,
    InstallationGoneError,
    InstallationRepo,
    RepoListing,
    UserInstallation,
)
from explorer.github.tarball import Snapshot
from explorer.github.webhook_verify import signature
from explorer.worker import scan_orchestrator
from explorer.worker.upstream import Upstream, UpstreamCache

RepoWriter = Callable[[Path, dict[str, str]], Path]
SHA = "c" * 40
WEBHOOK_SECRET = "wh-secret"


class FakeApp:
    """Giả lập GitHubApp: installation theo token người dùng, repo theo installation."""

    def __init__(self) -> None:
        self.by_user: dict[str, list[UserInstallation]] = {}
        self.repos: dict[int, list[InstallationRepo]] = {}
        self.gone: set[int] = set()
        self.forgotten: list[int] = []

    def user_installations(self, user_token: str) -> list[UserInstallation]:
        return self.by_user.get(user_token, [])

    def installation_token(self, installation_id: int) -> str:
        if installation_id in self.gone:
            raise InstallationGoneError("gỡ rồi")
        return f"inst-{installation_id}"

    def list_repositories(self, installation_id: int) -> RepoListing:
        self.installation_token(installation_id)
        return RepoListing(self.repos.get(installation_id, []), truncated=False)

    def find_repository(self, installation_id: int, owner: str,
                        name: str) -> InstallationRepo | None:
        self.installation_token(installation_id)
        for r in self.repos.get(installation_id, []):
            if (r.owner.lower(), r.name.lower()) == (owner.lower(), name.lower()):
                return r
        return None

    def forget(self, installation_id: int) -> None:
        self.forgotten.append(installation_id)


@pytest.fixture()
def gh(app_factory: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch,
       no_fallback: None) -> Iterator[tuple[FakeGitHub, FakeApp]]:
    oauth_fake, app_fake = FakeGitHub(), FakeApp()
    settings = Settings(github_client_id="cid", github_client_secret=SecretStr("csecret"))
    oauth = GitHubOAuth(settings, transport=httpx.MockTransport(oauth_fake.handler))
    # Đủ cấu hình để `github_app_enabled` bật (MeOut.github_connect_required đọc cờ này).
    for key, value in (("github_client_id", "cid"), ("github_client_secret", SecretStr("cs")),
                       ("github_app_id", "1"), ("github_app_private_key", SecretStr("k")),
                       ("github_app_slug", "explorer-test")):
        monkeypatch.setattr(get_settings(), key, value)
    monkeypatch.setattr(get_settings(), "github_webhook_secret", SecretStr(WEBHOOK_SECRET))
    monkeypatch.setattr(app_auth, "get_github_app", lambda settings=None: app_fake)
    app: Any = app_factory().app
    app.dependency_overrides[auth_router.get_github] = lambda: oauth
    app.dependency_overrides[auth_router.get_github_app] = lambda: app_fake
    yield oauth_fake, app_fake
    app.dependency_overrides.clear()


def _location(res: httpx2.Response) -> httpx.URL:
    assert res.status_code == 302, res.text
    return httpx.URL(res.headers["location"])


def connect(c: TestClient, code: str, step: str = "install") -> httpx.URL:
    """Bấm "Kết nối GitHub", cài App trên GitHub, quay về Setup URL rồi cấp quyền."""
    start = _location(c.get("/api/auth/github/install", params={"step": step}))
    if step == "install":
        assert start.host == "github.com"
        assert start.path == "/apps/explorer-test/installations/new"
        authorize = _location(c.get("/api/auth/github/setup",
                                    params={"installation_id": "1", "setup_action": "install",
                                            "state": start.params["state"]}))
    else:
        authorize = start
    assert authorize.path == "/login/oauth/authorize"
    return _location(c.get("/api/auth/github/callback",
                           params={"code": code, "state": authorize.params["state"]}))


def _user_inst(iid: int, account_id: int, login: str, kind: str = "User") -> UserInstallation:
    return UserInstallation(id=iid, account_id=account_id, account_login=login,
                            account_type=kind, suspended=False)


def test_password_user_must_connect_github_before_adding_repo(
        app_factory: Callable[[], TestClient], gh: tuple[FakeGitHub, FakeApp]) -> None:
    oauth, app = gh
    c = app_factory()
    register(c)
    status = c.get("/api/github/status").json()
    assert status["app_enabled"] and status["connect_required"] and not status["connected"]
    res = c.post("/api/repos/github", json={"url": "https://github.com/me/secret"})
    assert res.status_code == 409 and res.json()["detail"] == "github_not_connected"

    # Người dùng truy cập được cả installation của organization và của người khác: chỉ gắn
    # installation của chính tài khoản GitHub đã xác minh.
    oauth.add("k1", 4242, "me", [("me@example.com", True)])
    app.by_user["tok-k1"] = [_user_inst(70, 4242, "me"),
                             _user_inst(71, 999, "corp", "Organization"),
                             _user_inst(72, 555, "someone-else")]
    loc = connect(c, "k1")
    assert loc.path == "/console/repos" and loc.params["github"] == "connected"
    status = c.get("/api/github/status").json()
    assert status["connected"] and not status["connect_required"]
    assert [i["installation_id"] for i in status["installations"]] == [70]
    assert c.get("/api/me").json()["github_login"] == "me"  # danh tính GitHub được gắn luôn


def test_private_repo_listed_added_and_scanned_with_token(
        app_factory: Callable[[], TestClient], gh: tuple[FakeGitHub, FakeApp],
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, write_repo: RepoWriter) -> None:
    oauth, app = gh
    c = app_factory()
    register(c)
    oauth.add("k2", 77, "me", [("me@example.com", True)])
    app.by_user["tok-k2"] = [_user_inst(80, 77, "me")]
    app.repos[80] = [InstallationRepo(id=501, owner="me", name="secret", private=True,
                                      default_branch="main"),
                     InstallationRepo(id=502, owner="me", name="open", private=False,
                                      default_branch="main")]
    assert connect(c, "k2", step="authorize").params["github"] == "connected"

    listed = c.get("/api/github/repos").json()
    assert [(r["full_name"], r["private"], r["added_repo_id"]) for r in listed["repos"]] == [
        ("me/open", False, None), ("me/secret", True, None)]

    src = write_repo(tmp_path / "src", {"a.py": "def f():\n    return 1\n"})
    tokens: list[str | None] = []

    @contextmanager
    def fake_snapshot(url: str, ref: str | None, max_bytes: int, client: Any = None,
                      token: str | None = None) -> Iterator[Snapshot]:
        tokens.append(token)
        yield Snapshot(src, SHA)

    monkeypatch.setattr(scan_orchestrator, "fetch_snapshot", fake_snapshot)
    res = c.post("/api/repos/github", json={"url": "https://github.com/ME/Secret"})
    assert res.status_code == 201, res.text
    repo = res.json()
    assert tokens == ["inst-80"]
    assert repo["github_repo_id"] == 501 and repo["access_mode"] == "manual"
    assert repo["source_url"] == "https://github.com/me/secret" and repo["commit_sha"] == SHA
    again = c.post("/api/repos/github", json={"url": "https://github.com/me/secret",
                                              "name": "khac"})
    assert again.status_code == 409
    listed = c.get("/api/github/repos").json()
    assert [r["added_repo_id"] for r in listed["repos"]] == [None, repo["id"]]


def test_disconnect_revokes_private_repo_access(
        app_factory: Callable[[], TestClient], gh: tuple[FakeGitHub, FakeApp],
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, write_repo: RepoWriter) -> None:
    """Ngắt kết nối GitHub thì không đọc code, không kiểm commit, không quét lại repo private
    nữa, dù App vẫn cài trên GitHub và xin được token. Kết nối lại thì dùng được ngay."""
    oauth, app = gh
    c = app_factory()
    register(c)
    oauth.add("k3", 88, "me", [("me@example.com", True)])
    app.by_user["tok-k3"] = [_user_inst(81, 88, "me")]
    app.repos[81] = [InstallationRepo(id=601, owner="me", name="secret", private=True,
                                      default_branch="main")]
    assert connect(c, "k3", step="authorize").params["github"] == "connected"

    src = write_repo(tmp_path / "src", {"a.py": "def f():\n    return 1\n"})
    scans: list[str | None] = []

    @contextmanager
    def fake_snapshot(url: str, ref: str | None, max_bytes: int, client: Any = None,
                      token: str | None = None) -> Iterator[Snapshot]:
        scans.append(token)
        yield Snapshot(src, SHA)

    monkeypatch.setattr(scan_orchestrator, "fetch_snapshot", fake_snapshot)
    monkeypatch.setattr(code_source, "fetch_file",
                        lambda url, sha, path, token=None: b"def f():\n    return 1\n")
    c.app.state.upstream = UpstreamCache(  # type: ignore[attr-defined]
        checker=lambda repo: Upstream("github", SHA, datetime.now(UTC)))
    repo = c.post("/api/repos/github", json={"url": "https://github.com/me/secret"}).json()
    rid = repo["id"]
    assert scans == ["inst-81"]
    assert c.get(f"/api/repos/{rid}/code", params={"node": "a.py"}).status_code == 200
    assert c.get(f"/api/repos/{rid}/updates").status_code == 200

    assert c.delete("/api/github/installations/81").status_code == 204
    assert app.forgotten == [81]  # không còn workspace nào dùng: bỏ token đang cache
    for res in (c.get(f"/api/repos/{rid}/code", params={"node": "a.py"}),
                c.get(f"/api/repos/{rid}/updates"), c.post(f"/api/repos/{rid}/scan")):
        assert res.status_code == 409, res.text
        assert "ngắt kết nối GitHub" in res.json()["detail"]
    assert scans == ["inst-81"]  # không xin token hay tải mã nguồn thêm lần nào
    # Đồ thị đã quét vẫn xem được, và trạng thái repo không bị đổi sang failed.
    assert c.get(f"/api/repos/{rid}/tree").status_code == 200
    assert c.get(f"/api/repos/{rid}").json()["status"] == "ready"

    # Kết nối lại: dùng được ngay (repo vẫn giữ liên kết tới installation).
    assert connect(c, "k3", step="authorize").params["github"] == "connected"
    assert c.get(f"/api/repos/{rid}/code", params={"node": "a.py"}).status_code == 200
    assert c.post(f"/api/repos/{rid}/scan").status_code == 200

    # Installation bị tạm ngưng (webhook) cũng chặn như vậy, bỏ tạm ngưng thì mở lại.
    def hook(action: str) -> None:
        body = json.dumps({"action": action, "installation": {"id": 81}}).encode()
        res = c.post("/api/github/webhook", content=body, headers={
            "X-GitHub-Event": "installation",
            "X-Hub-Signature-256": signature(WEBHOOK_SECRET.encode(), body)})
        assert res.status_code == 204

    hook("suspend")
    assert c.get(f"/api/repos/{rid}/code", params={"node": "a.py"}).status_code == 409
    hook("unsuspend")
    assert c.get(f"/api/repos/{rid}/code", params={"node": "a.py"}).status_code == 200


def test_install_rejects_github_account_of_someone_else(
        app_factory: Callable[[], TestClient], gh: tuple[FakeGitHub, FakeApp]) -> None:
    oauth, app = gh
    first = app_factory()
    register(first)
    oauth.add("a", 1, "an", [("an@example.com", True)])
    app.by_user["tok-a"] = [_user_inst(10, 1, "an")]
    assert connect(first, "a").params["github"] == "connected"

    # Tài khoản khác dùng lại GitHub của người đầu: bị từ chối, không gắn installation.
    second = app_factory()
    register(second, email="b@b.vn", company="Bê")
    loc = connect(second, "a")
    assert loc.params["github_error"] == "github_linked_elsewhere"
    assert second.get("/api/github/status").json()["installations"] == []

    # Chưa cài App trên tài khoản của mình.
    oauth.add("b", 2, "binh", [("b@b.vn", True)])
    assert connect(second, "b").params["github_error"] == "github_not_installed"


def test_disconnect_and_webhook_uninstall(app_factory: Callable[[], TestClient],
                                          gh: tuple[FakeGitHub, FakeApp]) -> None:
    oauth, app = gh
    c = app_factory()
    register(c)
    oauth.add("w", 9, "me", [("me@example.com", True)])
    app.by_user["tok-w"] = [_user_inst(90, 9, "me"), _user_inst(91, 9, "me")]
    connect(c, "w")
    assert c.delete("/api/github/installations/90").status_code == 204
    assert c.delete("/api/github/installations/90").status_code == 404

    body = json.dumps({"action": "deleted", "installation": {"id": 91}}).encode()
    bad = c.post("/api/github/webhook", content=body,
                 headers={"X-GitHub-Event": "installation", "X-Hub-Signature-256": "sha256=0"})
    assert bad.status_code == 401
    ok = c.post("/api/github/webhook", content=body,
                headers={"X-GitHub-Event": "installation",
                         "X-Hub-Signature-256": signature(WEBHOOK_SECRET.encode(), body)})
    assert ok.status_code == 204
    assert app.forgotten == [90, 91]  # ngắt kết nối (90) và webhook gỡ App (91) đều bỏ token cache
    status = c.get("/api/github/status").json()
    assert status["installations"] == [] and status["connect_required"]
    actions = [e["action"] for e in c.get("/api/admin/audit").json()["items"]]
    assert actions.count("github.disconnected") == 2 and "github.connected" in actions


def test_member_cannot_connect(app_factory: Callable[[], TestClient],
                               gh: tuple[FakeGitHub, FakeApp]) -> None:
    admin = app_factory()
    register(admin)
    member = app_factory()
    invite_and_accept(admin, member, "dev@acme.vn")
    assert member.get("/api/auth/github/install").status_code == 403
    assert member.get("/api/github/repos").status_code == 403
    assert member.get("/api/github/status").json()["can_manage"] is False


def _create_workspace(c: TestClient) -> dict[str, Any]:
    """Hoàn tất hồ sơ sau lần đăng nhập GitHub đầu tiên: tạo workspace (là owner)."""
    res = c.post("/api/me/onboarding", json={"name": "Chủ Repo", "company_name": "Cá nhân",
                                             "accept_terms": True})
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def test_connect_required_flag_after_login(app_factory: Callable[[], TestClient],
                                           gh: tuple[FakeGitHub, FakeApp]) -> None:
    """Owner/admin chưa kết nối: /api/me báo `github_connect_required` để giao diện đưa thẳng
    tới bước kết nối. Thành viên thường không bị yêu cầu."""
    oauth, app = gh
    admin = app_factory()
    me = register(admin)
    assert me["github_connect_required"] is True
    member = app_factory()
    assert invite_and_accept(admin, member, "dev@acme.vn")["github_connect_required"] is False

    oauth.add("f1", 31, "me", [("me@example.com", True)])
    app.by_user["tok-f1"] = [_user_inst(310, 31, "me")]
    connect(admin, "f1", step="authorize")
    assert admin.get("/api/me").json()["github_connect_required"] is False


def test_github_login_links_installed_app(app_factory: Callable[[], TestClient],
                                          gh: tuple[FakeGitHub, FakeApp]) -> None:
    """Đăng nhập bằng GitHub khi App đã cài trên tài khoản: repo hiện ngay, không cần bấm
    "Kết nối GitHub". Lần đăng nhập đầu chưa có workspace nên chưa gắn được."""
    oauth, app = gh
    oauth.add("g1", 4100, "solo", [("solo@example.com", True)])
    app.by_user["tok-g1"] = [_user_inst(410, 4100, "solo"),
                             _user_inst(411, 999, "corp", "Organization")]
    app.repos[410] = [InstallationRepo(id=7001, owner="solo", name="secret", private=True,
                                       default_branch="main")]

    first = app_factory()
    assert _location(github_flow(first, "g1")).path == "/welcome"
    assert _create_workspace(first)["github_connect_required"] is True  # chưa có token lúc này

    again = app_factory()
    assert _location(github_flow(again, "g1")).path == "/welcome"
    me = again.get("/api/me").json()
    assert me["github_connect_required"] is False
    status = again.get("/api/github/status").json()
    assert [i["installation_id"] for i in status["installations"]] == [410]  # không gắn org
    assert [r["full_name"] for r in again.get("/api/github/repos").json()["repos"]] == [
        "solo/secret"]
    actions = [(e["action"], e["details"].get("via"))
               for e in again.get("/api/admin/audit").json()["items"]]
    assert ("github.connected", "login") in actions

    # Đăng nhập lần nữa: không gắn trùng, không ghi thêm nhật ký.
    _location(github_flow(app_factory(), "g1"))
    later = [e["action"] for e in again.get("/api/admin/audit").json()["items"]]
    assert later.count("github.connected") == 1


def test_github_login_ignores_app_errors(app_factory: Callable[[], TestClient],
                                         gh: tuple[FakeGitHub, FakeApp],
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub lỗi khi hỏi installation thì vẫn đăng nhập được, chỉ chưa gắn App."""
    oauth, app = gh
    oauth.add("e1", 4200, "flaky", [("flaky@example.com", True)])
    _location(github_flow(app_factory(), "e1"))
    first = app_factory()
    _location(github_flow(first, "e1"))
    _create_workspace(first)

    def boom(user_token: str) -> list[UserInstallation]:
        raise GitHubAppError("GitHub lỗi")

    monkeypatch.setattr(app, "user_installations", boom)
    c = app_factory()
    assert _location(github_flow(c, "e1")).path == "/welcome"
    assert c.get("/api/me").json()["github_connect_required"] is True


def test_production_without_app_still_requires_github(
        app_factory: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch,
        no_fallback: None, tmp_path: Path) -> None:
    """Không chạy cục bộ mà chưa cấu hình GitHub App: vẫn bắt kết nối GitHub (không quay về
    cách dán link), giao diện biết lỗi ở cấu hình máy chủ (`app_enabled = false`), và không ai
    được quét thư mục trên máy chủ."""
    monkeypatch.setattr(get_settings(), "app_base_url", "https://app.example.com")
    c = app_factory()
    me = register(c)
    assert me["github_connect_required"] is True
    status = c.get("/api/github/status").json()
    assert status["app_enabled"] is False and status["connect_required"] is True
    assert status["local_scan"] is False
    res = c.post("/api/repos/github", json={"url": "https://github.com/psf/requests"})
    assert res.status_code == 409 and res.json()["detail"] == "github_not_connected"
    assert c.post("/api/repos", json={"path": str(tmp_path)}).status_code == 403


def test_local_dev_without_app_keeps_old_add_form(app_factory: Callable[[], TestClient],
                                                  no_fallback: None) -> None:
    """Máy dev (localhost) chưa cấu hình App: không bắt kết nối, vẫn quét thư mục được."""
    c = app_factory()
    assert register(c)["github_connect_required"] is False
    status = c.get("/api/github/status").json()
    assert status["connect_required"] is False and status["local_scan"] is True
