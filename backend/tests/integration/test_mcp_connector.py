"""MCP connector qua HTTP: metadata OAuth, đăng ký client, trang đồng ý, token, refresh xoay
vòng, thu hồi, `/api/mcp` và cách ly workspace (connector/, docs/design/mcp-server.md).

Đi như Claude: đăng ký client (DCR), mở trang đồng ý bằng cookie phiên web, đổi mã lấy token
(PKCE S256), rồi gọi JSON-RPC tới `/api/mcp` với Bearer token.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import register

from explorer.core.config import get_settings
from explorer.store.models import Membership, User
from explorer.tenancy import TenantContext, create_repo, open_repo
from explorer.worker.scan_orchestrator import scan_repo

RepoWriter = Callable[[Path, dict[str, str]], Path]
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "kiem-tra-pkce-" + "a" * 40
FILES = {
    "app/core.py": (
        "class Engine:\n"
        "    def run(self):\n"
        "        return helper()\n\n\n"
        "def helper():\n"
        "    return 1\n"
    ),
}


def challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def register_client(c: TestClient, redirect_uri: str = CALLBACK) -> str:
    res = c.post("/api/oauth/register",
                 json={"client_name": "Claude", "redirect_uris": [redirect_uri],
                       "token_endpoint_auth_method": "none",
                       "grant_types": ["authorization_code", "refresh_token"]})
    assert res.status_code == 201, res.text
    client_id: str = res.json()["client_id"]
    return client_id


def authorize_params(client_id: str, redirect_uri: str = CALLBACK,
                     **extra: str) -> dict[str, str]:
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
              "code_challenge": challenge_of(VERIFIER), "code_challenge_method": "S256",
              "state": "trang-thai-1", "scope": "read:graph read:impact",
              "resource": get_settings().mcp_resource_url}
    params.update(extra)
    return params


def consent_form(c: TestClient, params: dict[str, str]) -> tuple[str, list[str]]:
    """Mở trang đồng ý, trả (csrf, danh sách tenant_id trong ô chọn workspace)."""
    res = c.get("/api/oauth/authorize", params=params)
    assert res.status_code == 200, res.text
    assert res.headers["x-frame-options"] == "DENY"
    csrf = re.search(r"name='csrf' value='([0-9a-f]+)'", res.text)
    assert csrf is not None, "trang không có form đồng ý"
    return csrf.group(1), re.findall(r"<option value='([0-9a-f-]{36})'", res.text)


def approve(c: TestClient, params: dict[str, str], tenant_id: str | None = None,
            decision: str = "approve") -> dict[str, list[str]]:
    csrf, tenants = consent_form(c, params)
    form = {**params, "csrf": csrf, "tenant_id": tenant_id or tenants[0], "decision": decision}
    res = c.post("/api/oauth/authorize", data=form)
    assert res.status_code == 302, res.text
    location = res.headers["location"]
    assert location.startswith(params["redirect_uri"])
    return parse_qs(urlsplit(location).query)


def exchange(c: TestClient, client_id: str, code: str, verifier: str = VERIFIER,
             redirect_uri: str = CALLBACK) -> Any:
    return c.post("/api/oauth/token",
                  data={"grant_type": "authorization_code", "code": code,
                        "redirect_uri": redirect_uri, "code_verifier": verifier,
                        "client_id": client_id,
                        "resource": get_settings().mcp_resource_url})


def connect(c: TestClient, tenant_id: str | None = None) -> dict[str, Any]:
    """Toàn bộ luồng OAuth; `c` đã đăng nhập (có cookie). Trả thân phản hồi của /token."""
    client_id = register_client(c)
    query = approve(c, authorize_params(client_id), tenant_id)
    res = exchange(c, client_id, query["code"][0])
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    body["client_id"] = client_id
    return body


def mcp(c: TestClient, token: str | None, method: str,
        params: dict[str, Any] | None = None) -> Any:
    headers = {"Accept": "application/json, text/event-stream"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return c.post("/api/mcp", headers=headers,
                  json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def call_tool(c: TestClient, token: str, name: str, **args: Any) -> tuple[bool, Any]:
    """Gọi tool, trả (isError, nội dung). Nội dung là dict khi tool thành công."""
    res = mcp(c, token, "tools/call", {"name": name, "arguments": args})
    assert res.status_code == 200, res.text
    result = res.json()["result"]
    text = result["content"][0]["text"]
    if result.get("isError"):
        return True, text
    return False, json.loads(text)


def scanned_repo(session: Session, email: str, tenant_id: str, root: Path) -> str:
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    ctx = TenantContext(uuid.UUID(tenant_id), user.id, "owner")
    repo = create_repo(session, ctx, "demo", str(root))
    scan_repo(session, open_repo(session, ctx, repo.id))
    session.commit()
    return str(repo.id)


@pytest.fixture()
def owner(app_factory: Callable[[], TestClient], no_fallback: None) -> TestClient:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    return c


def tenant_of(c: TestClient) -> str:
    tenant_id: str = c.get("/api/me").json()["tenant_id"]
    return tenant_id


# ---- metadata -----------------------------------------------------------------------------


def test_metadata(owner: TestClient) -> None:
    settings = get_settings()
    for path in ("/.well-known/oauth-protected-resource",
                 "/.well-known/oauth-protected-resource/api/mcp"):
        body = owner.get(path).json()
        assert body["resource"] == settings.mcp_resource_url
        assert body["authorization_servers"] == [settings.mcp_issuer]
    meta = owner.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == settings.mcp_issuer
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["token_endpoint_auth_methods_supported"] == ["none"]
    assert meta["registration_endpoint"].endswith("/api/oauth/register")


def test_mcp_without_token_is_401_with_resource_metadata(owner: TestClient) -> None:
    for token in (None, "khong-phai-token"):
        res = mcp(owner, token, "tools/list")
        assert res.status_code == 401
        header = res.headers["www-authenticate"]
        assert header.startswith("Bearer ")
        assert ('resource_metadata="'
                f'{get_settings().mcp_issuer}/.well-known/oauth-protected-resource"') in header


# ---- đăng ký client -----------------------------------------------------------------------


def test_register_rejects_bad_clients(owner: TestClient) -> None:
    bad = [
        {"redirect_uris": ["http://example.com/cb"]},
        {"redirect_uris": []},
        {"redirect_uris": [CALLBACK], "token_endpoint_auth_method": "client_secret_basic"},
        {"redirect_uris": [CALLBACK], "grant_types": ["client_credentials"]},
    ]
    for body in bad:
        res = owner.post("/api/oauth/register", json=body)
        assert res.status_code == 400, body
        assert res.json()["error"] in {"invalid_redirect_uri", "invalid_client_metadata"}


# ---- trang đồng ý -------------------------------------------------------------------------


def test_authorize_unknown_client_or_redirect_shows_page_not_redirect(owner: TestClient) -> None:
    res = owner.get("/api/oauth/authorize", params=authorize_params("cbx_khong-co"))
    assert res.status_code == 400 and "location" not in res.headers
    client_id = register_client(owner)
    res = owner.get("/api/oauth/authorize",
                    params=authorize_params(client_id, redirect_uri="https://evil.example/cb"))
    assert res.status_code == 400 and "location" not in res.headers


def test_authorize_bad_params_redirect_with_error(owner: TestClient) -> None:
    client_id = register_client(owner)
    cases = {"code_challenge_method": "plain", "scope": "write:all",
             "resource": "https://evil.example/api/mcp"}
    for key, value in cases.items():
        res = owner.get("/api/oauth/authorize",
                        params=authorize_params(client_id, **{key: value}))
        assert res.status_code == 302, key
        query = parse_qs(urlsplit(res.headers["location"]).query)
        assert query["error"][0] in {"invalid_request", "invalid_scope", "invalid_target"}
        assert query["state"] == ["trang-thai-1"]


def test_authorize_without_login_asks_to_sign_in(
        app_factory: Callable[[], TestClient], no_fallback: None, owner: TestClient) -> None:
    client_id = register_client(owner)
    stranger = app_factory()
    res = stranger.get("/api/oauth/authorize", params=authorize_params(client_id))
    assert res.status_code == 200
    assert "name='csrf'" not in res.text and "/login" in res.text


def test_authorize_post_needs_matching_csrf(owner: TestClient) -> None:
    client_id = register_client(owner)
    params = authorize_params(client_id)
    _, tenants = consent_form(owner, params)
    form = {**params, "csrf": "0" * 64, "tenant_id": tenants[0], "decision": "approve"}
    res = owner.post("/api/oauth/authorize", data=form)
    assert res.status_code == 400 and "location" not in res.headers
    # Đổi tham số sau khi trang đã ký (ví dụ redirect khác) cũng không qua
    csrf, _ = consent_form(owner, params)
    form = {**params, "state": "khac", "csrf": csrf, "tenant_id": tenants[0],
            "decision": "approve"}
    assert owner.post("/api/oauth/authorize", data=form).status_code == 400


def test_deny_redirects_access_denied(owner: TestClient) -> None:
    client_id = register_client(owner)
    query = approve(owner, authorize_params(client_id), decision="deny")
    assert query["error"] == ["access_denied"]
    assert query["state"] == ["trang-thai-1"]
    assert query["iss"] == [get_settings().mcp_issuer]
    assert "code" not in query


# ---- token --------------------------------------------------------------------------------


def test_code_is_single_use_and_needs_pkce(owner: TestClient) -> None:
    client_id = register_client(owner)
    query = approve(owner, authorize_params(client_id))
    assert query["state"] == ["trang-thai-1"]
    assert query["iss"] == [get_settings().mcp_issuer]
    code = query["code"][0]
    wrong = exchange(owner, client_id, code, verifier="b" * 50)
    assert wrong.status_code == 400 and wrong.json()["error"] == "invalid_grant"
    # PKCE sai đã làm mã hết hiệu lực, verifier đúng cũng không dùng lại được
    again = exchange(owner, client_id, code)
    assert again.status_code == 400 and again.json()["error"] == "invalid_grant"

    code = approve(owner, authorize_params(client_id))["code"][0]
    ok = exchange(owner, client_id, code)
    assert ok.status_code == 200, ok.text
    assert ok.headers["cache-control"] == "no-store"
    body = ok.json()
    assert body["token_type"] == "Bearer" and body["scope"] == "read:graph read:impact"
    assert exchange(owner, client_id, code).json()["error"] == "invalid_grant"


def test_token_requires_form_body(owner: TestClient) -> None:
    res = owner.post("/api/oauth/token", json={"grant_type": "authorization_code"})
    assert res.status_code == 400 and res.json()["error"] == "invalid_request"


def test_refresh_rotates_and_reuse_revokes_family(owner: TestClient) -> None:
    first = connect(owner)
    client_id = first["client_id"]
    res = owner.post("/api/oauth/token", data={"grant_type": "refresh_token",
                                               "refresh_token": first["refresh_token"],
                                               "client_id": client_id})
    assert res.status_code == 200, res.text
    second = res.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert mcp(owner, second["access_token"], "tools/list").status_code == 200
    # Refresh token cũ bị dùng lại: coi như bị lộ, thu hồi cả họ
    reuse = owner.post("/api/oauth/token", data={"grant_type": "refresh_token",
                                                 "refresh_token": first["refresh_token"],
                                                 "client_id": client_id})
    assert reuse.status_code == 400 and reuse.json()["error"] == "invalid_grant"
    assert mcp(owner, second["access_token"], "tools/list").status_code == 401
    after = owner.post("/api/oauth/token", data={"grant_type": "refresh_token",
                                                 "refresh_token": second["refresh_token"],
                                                 "client_id": client_id})
    assert after.json()["error"] == "invalid_grant"


def test_refresh_with_other_client_is_invalid_grant(owner: TestClient) -> None:
    tokens = connect(owner)
    other = register_client(owner)
    res = owner.post("/api/oauth/token", data={"grant_type": "refresh_token",
                                               "refresh_token": tokens["refresh_token"],
                                               "client_id": other})
    assert res.status_code == 400 and res.json()["error"] == "invalid_grant"


def test_revoke(owner: TestClient) -> None:
    tokens = connect(owner)
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 200
    res = owner.post("/api/oauth/revoke", data={"token": tokens["access_token"]})
    assert res.status_code == 200
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 401
    # Token lạ: vẫn 200 (RFC 7009)
    assert owner.post("/api/oauth/revoke", data={"token": "la"}).status_code == 200


# ---- /api/mcp và tool ---------------------------------------------------------------------


def test_initialize_and_list_tools(owner: TestClient) -> None:
    token = connect(owner)["access_token"]
    init = mcp(owner, token, "initialize",
               {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"}})
    assert init.status_code == 200, init.text
    assert init.json()["result"]["serverInfo"]["name"] == "codebase-explorer"
    tools = mcp(owner, token, "tools/list").json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"list_repos", "search_nodes", "get_node", "get_neighbors"}
    for tool in tools:
        assert len(tool["name"]) <= 64
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["title"]


def test_tools_read_graph(owner: TestClient, session: Session, tmp_path: Path,
                         write_repo: RepoWriter) -> None:
    repo_id = scanned_repo(session, "owner@acme.vn", tenant_of(owner),
                           write_repo(tmp_path / "demo", FILES))
    token = connect(owner)["access_token"]

    failed, listed = call_tool(owner, token, "list_repos")
    assert not failed and [r["id"] for r in listed["repos"]] == [repo_id]

    failed, found = call_tool(owner, token, "search_nodes", repo="DEMO", query="run")
    assert not failed
    assert "app/core.py::Engine.run" in {n["id"] for n in found["results"]}

    failed, node = call_tool(owner, token, "get_node", repo=repo_id, node="app/core.py")
    assert not failed
    assert {c["id"] for c in node["children"]} >= {"app/core.py::Engine", "app/core.py::helper"}
    assert "docstring" not in node["node"]

    failed, hood = call_tool(owner, token, "get_neighbors", repo=repo_id,
                             node="app/core.py::Engine.run")
    assert not failed
    assert ("app/core.py::Engine.run", "app/core.py::helper") in {
        (e["source"], e["target"]) for e in hood["edges"]}
    assert hood["limitations"]

    failed, message = call_tool(owner, token, "get_node", repo=repo_id, node="khong/co.py")
    assert failed and "search_nodes" in message
    failed, message = call_tool(owner, token, "get_neighbors", repo=repo_id, node="app")
    assert failed


# ---- cách ly workspace và quyền -----------------------------------------------------------


def test_token_of_other_workspace_cannot_see_repo(
        app_factory: Callable[[], TestClient], no_fallback: None, owner: TestClient,
        session: Session, tmp_path: Path, write_repo: RepoWriter) -> None:
    repo_id = scanned_repo(session, "owner@acme.vn", tenant_of(owner),
                           write_repo(tmp_path / "demo", FILES))
    other = app_factory()
    register(other, email="khac@globex.vn", company="Globex")
    token = connect(other)["access_token"]

    failed, listed = call_tool(other, token, "list_repos")
    assert not failed and listed["repos"] == []
    for name, args in (("get_node", {"repo": repo_id, "node": "app/core.py"}),
                       ("search_nodes", {"repo": repo_id, "query": "run"}),
                       ("search_nodes", {"repo": "demo", "query": "run"}),
                       ("get_neighbors", {"repo": repo_id, "node": "app/core.py::Engine.run"})):
        failed, message = call_tool(other, token, name, **args)
        assert failed, name
        assert "Không tìm thấy repo" in message


def test_cannot_authorize_into_workspace_user_is_not_in(
        app_factory: Callable[[], TestClient], no_fallback: None, owner: TestClient) -> None:
    other = app_factory()
    register(other, email="khac@globex.vn", company="Globex")
    client_id = register_client(other)
    params = authorize_params(client_id)
    csrf, _ = consent_form(other, params)
    form = {**params, "csrf": csrf, "tenant_id": tenant_of(owner), "decision": "approve"}
    res = other.post("/api/oauth/authorize", data=form)
    assert res.status_code == 400 and "location" not in res.headers


def test_removed_member_token_stops_working(owner: TestClient, session: Session) -> None:
    tokens = connect(owner)
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 200
    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None
    member = session.get(Membership, (uuid.UUID(tenant_of(owner)), user.id))
    assert member is not None
    member.is_active = False
    session.commit()
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 401


def test_deactivated_user_token_stops_working(owner: TestClient, session: Session) -> None:
    tokens = connect(owner)
    user = session.scalar(select(User).where(User.email == "owner@acme.vn"))
    assert user is not None
    user.is_active = False
    session.commit()
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 401


def test_disabled_connector_is_404(owner: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    tokens = connect(owner)
    monkeypatch.setattr(get_settings(), "mcp_enabled", False)
    assert mcp(owner, tokens["access_token"], "tools/list").status_code == 404
    assert owner.get("/.well-known/oauth-authorization-server").status_code == 404
