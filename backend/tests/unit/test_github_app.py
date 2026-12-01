"""GitHub App: JWT, token installation, liệt kê repo và installation, chữ ký webhook, tải repo
private bằng token. Không gọi mạng thật: dùng `httpx.MockTransport` giả lập GitHub."""

from __future__ import annotations

import io
import json
import tarfile
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from explorer.github.app_auth import (
    PER_PAGE,
    GitHubApp,
    GitHubAppError,
    InstallationGoneError,
    normalize_pem,
)
from explorer.github.contents import fetch_file
from explorer.github.tarball import GitHubSourceError, fetch_snapshot
from explorer.github.webhook_verify import signature, verify_signature

SHA = "b" * 40
NOW = 1_800_000_000.0


@pytest.fixture(scope="module")
def keys() -> tuple[str, Any]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return pem, key.public_key()


class FakeApi:
    """Giả lập API GitHub cho App: đếm số lần xin token, trả repo theo trang."""

    def __init__(self, repo_count: int = 3, gone: frozenset[int] = frozenset()) -> None:
        self.token_calls = 0
        self.repo_count = repo_count
        self.gone = gone
        self.auth: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.auth.append(request.headers.get("authorization", ""))
        if path.startswith("/app/installations/") and path.endswith("/access_tokens"):
            iid = int(path.split("/")[3])
            if iid in self.gone:
                return httpx.Response(404, json={"message": "Not Found"})
            self.token_calls += 1
            # GitHub trả token ở trường `token` (status 201), không phải `access_token`.
            return httpx.Response(201, json={"token": f"inst-{iid}-{self.token_calls}"})
        if path == "/installation/repositories":
            page = int(request.url.params["page"])
            start = (page - 1) * PER_PAGE
            ids = range(start, min(start + PER_PAGE, self.repo_count))
            return httpx.Response(200, json={"repositories": [
                {"id": i, "name": f"r{i}", "private": i % 2 == 0, "default_branch": "main",
                 "owner": {"login": "me"}} for i in ids]})
        if path == "/user/installations":
            return httpx.Response(200, json={"installations": [
                {"id": 7, "account": {"id": 42, "login": "me", "type": "User"}},
                {"id": 8, "account": {"id": 99, "login": "corp", "type": "Organization"},
                 "suspended_at": "2026-01-01T00:00:00Z"},
                {"id": "bad"},
            ]})
        if path == "/repos/me/secret":
            return httpx.Response(200, json={"id": 5, "name": "secret", "private": True,
                                             "owner": {"login": "me"}})
        return httpx.Response(404)


def _app(pem: str, api: FakeApi, clock: list[float]) -> GitHubApp:
    return GitHubApp("123", pem, transport=httpx.MockTransport(api.handler),
                     clock=lambda: clock[0])


def test_app_jwt_is_signed_with_app_key(keys: tuple[str, Any]) -> None:
    pem, public = keys
    app = _app(pem, FakeApi(), [NOW])
    claims = jwt.decode(app.app_jwt(), public, algorithms=["RS256"],
                        options={"verify_exp": False, "verify_iat": False})
    assert claims["iss"] == "123"
    assert claims["exp"] - claims["iat"] <= 600  # GitHub cho tối đa 10 phút


def test_normalize_pem_accepts_escaped_newlines(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    escaped = pem.replace("\n", "\\n")
    assert normalize_pem(escaped) == pem.strip()


def test_bad_key_gives_safe_error() -> None:
    with pytest.raises(GitHubAppError, match="khoá riêng"):
        GitHubApp("1", "not a key").app_jwt()


def test_installation_token_is_cached_until_near_expiry(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    api, clock = FakeApi(), [NOW]
    app = _app(pem, api, clock)
    assert app.installation_token(7) == "inst-7-1"
    clock[0] += 3000  # còn 10 phút: vẫn dùng token cũ
    assert app.installation_token(7) == "inst-7-1"
    clock[0] += 400  # còn dưới 5 phút: xin token mới
    assert app.installation_token(7) == "inst-7-2"
    assert api.token_calls == 2
    assert api.auth[0].startswith("Bearer ey")  # xin token bằng JWT của App


def test_removed_installation_raises_gone(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    app = _app(pem, FakeApi(gone=frozenset({9})), [NOW])
    with pytest.raises(InstallationGoneError):
        app.installation_token(9)


def test_list_repositories_follows_pages(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    api = FakeApi(repo_count=PER_PAGE + 5)
    listing = _app(pem, api, [NOW]).list_repositories(7)
    assert len(listing.repos) == PER_PAGE + 5 and not listing.truncated
    assert listing.repos[0].full_name == "me/r0" and listing.repos[0].private
    assert all(a == "Bearer inst-7-1" for a in api.auth[1:])


def test_user_installations_parses_and_skips_bad_items(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    found = _app(pem, FakeApi(), [NOW]).user_installations("user-token")
    assert [(i.id, i.account_id, i.account_type, i.suspended) for i in found] == [
        (7, 42, "User", False), (8, 99, "Organization", True)]


def test_find_repository(keys: tuple[str, Any]) -> None:
    pem, _ = keys
    app = _app(pem, FakeApi(), [NOW])
    found = app.find_repository(7, "me", "secret")
    assert found is not None and found.private and found.id == 5
    assert app.find_repository(7, "me", "nope") is None


def test_webhook_signature() -> None:
    body = json.dumps({"action": "deleted"}).encode()
    good = signature(b"s3cret", body)
    assert verify_signature(b"s3cret", body, good)
    assert not verify_signature(b"other", body, good)
    assert not verify_signature(b"s3cret", body + b" ", good)
    assert not verify_signature(b"s3cret", body, None)
    assert not verify_signature(b"", body, signature(b"", body))


def _tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"def f():\n    return 1\n"
        info = tarfile.TarInfo("me-secret-bbbbbbb/a.py")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _private_github(seen: list[tuple[str, str]]) -> httpx.Client:
    """Repo private: chỉ trả dữ liệu khi có token; tarball chuyển hướng sang codeload."""

    def handler(request: httpx.Request) -> httpx.Response:
        url, auth = str(request.url), request.headers.get("authorization", "")
        seen.append((url, auth))
        if url.startswith("https://codeload.github.com/"):
            return httpx.Response(200, content=_tarball())
        if auth != "Bearer tok":
            return httpx.Response(404)
        if url == "https://api.github.com/repos/me/secret/commits/main":
            return httpx.Response(200, text=SHA)
        if url == f"https://api.github.com/repos/me/secret/tarball/{SHA}":
            return httpx.Response(302, headers={
                "location": f"https://codeload.github.com/me/secret/legacy.tar.gz/{SHA}?t=x"})
        if url == f"https://api.github.com/repos/me/secret/contents/a.py?ref={SHA}":
            assert request.headers["accept"] == "application/vnd.github.raw"
            return httpx.Response(200, content=b"l1\nl2\n")
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_private_snapshot_uses_token_and_drops_it_on_redirect() -> None:
    seen: list[tuple[str, str]] = []
    with (_private_github(seen) as client,
          fetch_snapshot("https://github.com/me/secret", "main", 1_000_000, client,
                         token="tok") as snap):
        assert (snap.root / "a.py").is_file()
    codeload = [auth for url, auth in seen if "codeload" in url]
    assert codeload == [""]  # token không bị gửi sang host khác khi chuyển hướng


def test_private_repo_without_token_is_not_found() -> None:
    with (_private_github([]) as client, pytest.raises(GitHubSourceError, match="kết nối"),
          fetch_snapshot("https://github.com/me/secret", "main", 1_000_000, client)):
        pass


def test_private_file_read_uses_contents_api() -> None:
    with _private_github([]) as client:
        assert fetch_file("https://github.com/me/secret", SHA, "a.py", client=client,
                          token="tok") == b"l1\nl2\n"
