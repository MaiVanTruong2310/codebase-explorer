"""Phần auth không cần DB: mật khẩu, token, email, slug, state OAuth, PKCE, giới hạn đăng
nhập sai, kiểm tra Origin, client GitHub (giả lập bằng httpx.MockTransport)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr
from starlette.requests import Request

from explorer.api.main import origin_allowed
from explorer.auth.accounts import AccountError, normalize_email, slugify
from explorer.auth.github import GitHubAuthError, GitHubOAuth, OAuthState, code_challenge
from explorer.auth.passwords import (
    WeakPasswordError,
    check_policy,
    hash_password,
    verify_password,
)
from explorer.auth.rate_limit import LoginLimiter
from explorer.auth.tokens import hash_token, new_token
from explorer.core.config import Settings


def test_password_hash_and_verify() -> None:
    h = hash_password("dung-mat-khau-1")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "dung-mat-khau-1")
    assert not verify_password(h, "sai-mat-khau")
    assert not verify_password(None, "dung-mat-khau-1")  # tài khoản không có mật khẩu
    assert not verify_password("không-phải-hash", "x")
    assert not verify_password(h, "x" * 1000)


def test_password_policy() -> None:
    with pytest.raises(WeakPasswordError):
        check_policy("ngan")
    with pytest.raises(WeakPasswordError):
        check_policy("x" * 257)
    check_policy("du-tam-ky-tu")


def test_tokens_are_random_and_hashed() -> None:
    raw1, h1 = new_token()
    raw2, h2 = new_token()
    assert raw1 != raw2 and h1 != h2
    assert hash_token(raw1) == h1 and len(h1) == 32
    assert raw1.encode() not in h1


def test_normalize_email() -> None:
    assert normalize_email("  An.Nguyen@Example.COM ") == "an.nguyen@example.com"
    for bad in ("", "khong-co-a-cong", "a@b", "a b@c.vn", "@c.vn"):
        with pytest.raises(AccountError):
            normalize_email(bad)


def test_slugify() -> None:
    assert slugify("Công ty Ánh Dương") == "cong-ty-anh-duong"
    assert slugify("Đại Việt  Tech!!") == "dai-viet-tech"
    assert slugify("***") == "workspace"
    assert len(slugify("a" * 200)) <= 48


def test_oauth_state_roundtrip_and_tamper() -> None:
    st = OAuthState.new("login", "invite-token")
    back = OAuthState.decode(st.encode())
    assert back == st
    assert OAuthState.decode("không-phải-base64") is None
    assert OAuthState.decode("") is None
    bad_mode = OAuthState(st.state, st.verifier, "admin", None).encode()
    assert OAuthState.decode(bad_mode) is None


def test_pkce_challenge_matches_rfc7636_example() -> None:
    # RFC 7636, phụ lục B.
    verifier = "dBjftJeZ4CVP-mJ92IqoFjjgbt3K9Yc2RvMG2mGDSmn4"
    assert code_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_login_limiter_blocks_after_max_and_resets() -> None:
    limiter = LoginLimiter(max_failures=3, window_seconds=60)
    for _ in range(3):
        assert not limiter.blocked("email:a", "ip:1")
        limiter.fail("email:a", "ip:1")
    assert limiter.blocked("email:a")
    assert limiter.blocked("email:b", "ip:1")  # cùng IP, email khác
    limiter.reset("email:a")
    assert not limiter.blocked("email:a")
    assert limiter.blocked("ip:1")


def _request(method: str, headers: dict[str, str]) -> Request:
    raw = [(k.encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": method, "headers": raw, "path": "/api/x"})


def test_origin_check() -> None:
    assert origin_allowed(_request("GET", {"origin": "https://evil.example"}))
    assert not origin_allowed(_request("POST", {"origin": "https://evil.example"}))
    assert origin_allowed(_request("POST", {"origin": "http://localhost:5173"}))
    assert origin_allowed(_request("DELETE", {}))  # không phải trình duyệt
    assert not origin_allowed(_request("PATCH", {"sec-fetch-site": "cross-site"}))


def _github(handler: httpx.MockTransport) -> GitHubOAuth:
    settings = Settings(github_client_id="cid", github_client_secret=SecretStr("csecret"),
                        app_base_url="http://localhost:5173")
    return GitHubOAuth(settings, transport=handler)


def test_github_authorize_url_has_state_and_pkce() -> None:
    gh = _github(httpx.MockTransport(lambda r: httpx.Response(500)))
    st = OAuthState.new("login", None)
    url = httpx.URL(gh.authorize_url(st))
    assert url.host == "github.com" and url.path == "/login/oauth/authorize"
    q = url.params
    assert q["client_id"] == "cid" and q["state"] == st.state
    assert q["code_challenge"] == code_challenge(st.verifier)
    assert q["code_challenge_method"] == "S256"
    assert q["redirect_uri"] == "http://localhost:5173/api/auth/github/callback"
    assert "csecret" not in str(url)


def test_github_exchange_and_identity() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            form = dict(httpx.QueryParams(request.content.decode()))
            seen.update(form)
            return httpx.Response(200, json={"access_token": "gho_test", "token_type": "bearer"})
        assert request.headers["authorization"] == "Bearer gho_test"
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 42, "login": "an", "name": "Nguyễn An"})
        return httpx.Response(200, json=[
            {"email": "Phu@Example.com", "verified": True, "primary": False},
            {"email": "chua@xac.minh", "verified": False, "primary": False},
            {"email": "An@Example.com", "verified": True, "primary": True},
        ])

    gh = _github(httpx.MockTransport(handler))
    token = gh.exchange_code("code-1", "verifier-1")
    assert token == "gho_test"
    assert seen["code"] == "code-1" and seen["code_verifier"] == "verifier-1"
    assert seen["client_secret"] == "csecret"
    ident = gh.fetch_identity(token)
    assert ident.id == "42" and ident.login == "an" and ident.name == "Nguyễn An"
    assert ident.verified_emails == ("an@example.com", "phu@example.com")


def test_github_errors_do_not_leak_token() -> None:
    def denied(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "bad_verification_code"})

    with pytest.raises(GitHubAuthError) as info:
        _github(httpx.MockTransport(denied)).exchange_code("code-x", "v")
    assert "code-x" not in str(info.value)

    def broken(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, content=json.dumps([]).encode())

    with pytest.raises(GitHubAuthError) as info2:
        _github(httpx.MockTransport(broken)).fetch_identity("gho_secret")
    assert "gho_secret" not in str(info2.value)
