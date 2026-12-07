"""Hàm thuần của OAuth connector (connector/oauth_store.py): redirect_uri, scope, PKCE."""

from __future__ import annotations

import base64
import hashlib

import pytest

from explorer.connector import oauth_store as store
from explorer.connector.oauth_store import OAuthError
from explorer.core.config import get_settings

CLAUDE_CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 43 + "-._~abc"


def challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@pytest.mark.parametrize("uri", [
    CLAUDE_CALLBACK,
    "http://localhost:33418/callback",
    "http://127.0.0.1/callback",
    "http://[::1]:8080/cb",
])
def test_valid_redirect_uri_accepts_https_and_loopback(uri: str) -> None:
    assert store.valid_redirect_uri(uri)


@pytest.mark.parametrize("uri", [
    "",
    "http://example.com/callback",          # http không phải loopback
    "https://claude.ai/cb#frag",            # có fragment
    "javascript:alert(1)",
    "claude://callback",                    # scheme lạ
    "https:///no-host",
    "https://a.vn/" + "x" * store.MAX_URI_LENGTH,
])
def test_valid_redirect_uri_rejects(uri: str) -> None:
    assert not store.valid_redirect_uri(uri)


def test_redirect_allowed_exact_match() -> None:
    assert store.redirect_allowed([CLAUDE_CALLBACK], CLAUDE_CALLBACK)
    assert not store.redirect_allowed([CLAUDE_CALLBACK], CLAUDE_CALLBACK + "/x")
    assert not store.redirect_allowed([CLAUDE_CALLBACK], "https://claude.ai/api/mcp/other")


def test_redirect_allowed_loopback_ignores_port_only() -> None:
    registered = ["http://localhost:1111/callback"]
    assert store.redirect_allowed(registered, "http://localhost:54321/callback")
    assert store.redirect_allowed(registered, "http://127.0.0.1:54321/callback")
    assert not store.redirect_allowed(registered, "http://localhost:54321/other")
    assert not store.redirect_allowed(registered, "http://localhost:54321/callback?x=1")
    # https đã đăng ký không mở đường cho loopback, và ngược lại
    loopback_same_path = "http://localhost:1/api/mcp/auth_callback"
    assert not store.redirect_allowed([CLAUDE_CALLBACK], loopback_same_path)
    assert not store.redirect_allowed(registered, "https://localhost:1111/callback")


def test_parse_scope_defaults_and_order() -> None:
    assert store.parse_scope(None) == store.DEFAULT_SCOPE
    assert store.parse_scope("") == store.DEFAULT_SCOPE
    assert store.parse_scope("offline_access") == store.DEFAULT_SCOPE
    assert store.parse_scope("read:impact read:graph") == "read:graph read:impact"
    assert store.parse_scope("read:graph offline_access") == "read:graph"


def test_parse_scope_rejects_unknown() -> None:
    with pytest.raises(OAuthError) as info:
        store.parse_scope("read:graph write:all")
    assert info.value.error == "invalid_scope"


def test_pkce_s256() -> None:
    challenge = challenge_of(VERIFIER)
    assert store.valid_challenge(challenge, "S256")
    assert not store.valid_challenge(challenge, "plain")
    assert not store.valid_challenge(challenge, None)
    assert not store.valid_challenge("ngắn", "S256")
    assert store.pkce_matches(VERIFIER, challenge)
    assert not store.pkce_matches(VERIFIER + "x", challenge)
    assert not store.pkce_matches("too-short", challenge_of("too-short"))  # verifier < 43 ký tự
    assert not store.pkce_matches("", challenge)


def test_resource_ok() -> None:
    resource = get_settings().mcp_resource_url
    assert store.resource_ok(None)
    assert store.resource_ok(resource)
    assert store.resource_ok(resource + "/")
    assert not store.resource_ok("https://evil.example/api/mcp")
    assert not store.resource_ok(resource + "/khac")
