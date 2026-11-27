"""Chặn truy cập tạm bằng HTTP Basic: chặn mọi route trừ /api/health."""

from __future__ import annotations

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from explorer.api.access_gate import BasicAuthGate


def _ok(_request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def _client() -> TestClient:
    app = Starlette(routes=[Route("/api/health", _ok), Route("/api/repos", _ok)])
    app.add_middleware(BasicAuthGate, user="u", password="p")
    return TestClient(app)


def test_health_is_exempt() -> None:
    assert _client().get("/api/health").status_code == 200


def test_requires_credentials() -> None:
    resp = _client().get("/api/repos")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"].startswith("Basic")


def test_accepts_correct_and_rejects_wrong_credentials() -> None:
    client = _client()
    assert client.get("/api/repos", auth=("u", "p")).status_code == 200
    assert client.get("/api/repos", auth=("u", "x")).status_code == 401
    bad = client.get("/api/repos", headers={"Authorization": "Basic !!!"})
    assert bad.status_code == 401
