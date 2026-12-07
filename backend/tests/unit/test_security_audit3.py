"""Đợt rà soát bảo mật thứ ba, phần không cần DB: IP client sau proxy, cookie state OAuth có
chữ ký và hạn, bộ giới hạn có trần bộ nhớ, header bảo mật, metadata C# nhiều namespace."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from explorer.analysis import OVERRIDES, analyze
from explorer.analysis.parsing.csharp import extract_source, first_branch
from explorer.api.client_ip import ClientIpMiddleware
from explorer.api.hardening import OriginCheck, SecurityHeaders
from explorer.auth import github
from explorer.auth.github import OAuthState
from explorer.auth.rate_limit import LoginLimiter, SendLimiter


async def _echo(request: Request) -> JSONResponse:
    host = request.client.host if request.client else None
    return JSONResponse({"ip": host, "scheme": request.url.scheme})


def _client(**kw: Any) -> TestClient:
    app = Starlette(routes=[Route("/api/x", _echo, methods=["GET", "POST"])])
    app.add_middleware(ClientIpMiddleware, **kw)
    return TestClient(app)


# --- IP client ---

def test_forwarded_for_is_never_trusted() -> None:
    c = _client(header="x-real-ip", trust_proto=True)
    res = c.get("/api/x", headers={"x-forwarded-for": "1.2.3.4"})
    assert res.json()["ip"] == "testclient"


def test_single_valid_real_ip_is_used() -> None:
    c = _client(header="x-real-ip")
    assert c.get("/api/x", headers={"x-real-ip": "203.0.113.9"}).json()["ip"] == "203.0.113.9"
    # Không phải IP, hoặc trống: giữ địa chỉ TCP.
    assert c.get("/api/x", headers={"x-real-ip": "evil"}).json()["ip"] == "testclient"


def test_duplicate_real_ip_headers_are_ignored() -> None:
    c = _client(header="x-real-ip")
    res = c.get("/api/x", headers=[("x-real-ip", "1.1.1.1"), ("x-real-ip", "2.2.2.2")])
    assert res.json()["ip"] == "testclient"


def test_header_not_configured_keeps_tcp_address() -> None:
    c = _client()
    assert c.get("/api/x", headers={"x-real-ip": "203.0.113.9"}).json()["ip"] == "testclient"


def test_forwarded_proto_only_when_trusted() -> None:
    assert _client(trust_proto=True).get(
        "/api/x", headers={"x-forwarded-proto": "https"}).json()["scheme"] == "https"
    assert _client().get(
        "/api/x", headers={"x-forwarded-proto": "https"}).json()["scheme"] == "http"
    assert _client(trust_proto=True).get(
        "/api/x", headers={"x-forwarded-proto": "gopher"}).json()["scheme"] == "http"


# --- Header bảo mật và kiểm Origin ---

def test_security_headers_and_origin_check() -> None:
    app = Starlette(routes=[Route("/api/x", _echo, methods=["GET", "POST"]),
                            Route("/page", _echo)])
    app.add_middleware(OriginCheck, allowed=lambda r: r.method == "GET")
    app.add_middleware(SecurityHeaders)
    c = TestClient(app)
    res = c.get("/api/x")
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-frame-options"] == "DENY"
    assert "cache-control" not in c.get("/page").headers
    blocked = c.post("/api/x")
    assert blocked.status_code == 403
    assert blocked.headers["x-content-type-options"] == "nosniff"


# --- Cookie state OAuth ---

def test_oauth_state_is_signed() -> None:
    st = OAuthState.new("link", None, user="u-1")
    raw = st.encode()
    assert OAuthState.decode(raw) == st
    payload, _, mac = raw.partition(".")
    assert OAuthState.decode(f"{payload}.{'A' * len(mac)}") is None
    assert OAuthState.decode(payload) is None  # thiếu chữ ký
    assert OAuthState.decode(f"{payload}.chữ-ký-không-ascii") is None  # không ném lỗi


def test_oauth_state_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = OAuthState.new("login", None).encode()
    later = time.time() + github.STATE_TTL_SECONDS + 1
    monkeypatch.setattr(github.time, "time", lambda: later)
    assert OAuthState.decode(raw) is None


# --- Bộ giới hạn ---

def test_limiter_hit_is_atomic_and_counts_every_attempt() -> None:
    limiter = LoginLimiter(max_failures=2, window_seconds=60)
    assert limiter.hit("ip:1") and limiter.hit("ip:1")
    assert not limiter.hit("ip:1")
    assert limiter.blocked("ip:1")


def test_limiter_memory_is_bounded() -> None:
    limiter = LoginLimiter(max_failures=5, window_seconds=60, max_keys=100)
    for i in range(1_000):
        limiter.fail(f"email:{i}@x.vn")
    assert len(limiter) <= 100
    # Kiểm tra một khoá không tạo khoá mới.
    for i in range(1_000, 1_100):
        limiter.blocked(f"email:{i}@x.vn")
    assert len(limiter) <= 100


def test_send_limiter_counts_both_keys() -> None:
    limiter = SendLimiter(per_target=1, per_ip=5, window_seconds=60)
    assert limiter.allow("a@x.vn", "ip")
    assert not limiter.allow("a@x.vn", "ip")
    assert limiter.allow("b@x.vn", "ip")


# --- C# nhiều namespace ---

def test_csharp_metadata_stays_with_its_namespace(tmp_path: Path) -> None:
    src = ("namespace V1 { class Base { public virtual void Run() { } }\n"
           "  class User : Base { public void Run() { } } }\n"
           "namespace V2 { class Base { public virtual void Run() { } }\n"
           "  class User : Base { public override void Run() { } } }\n")
    cs = extract_source(src, "U.cs")
    # Chỉ `User.Run` của V2 có `override`; trước khi sửa, việc đổi tên làm mất hoặc gán nhầm.
    assert cs.overrides == {"V2.User.Run()"}
    (tmp_path / "U.cs").write_text(src, encoding="utf-8")
    overrides = {(e.source, e.target) for e in analyze(tmp_path).edges if e.kind == OVERRIDES}
    assert ("U.cs::V2.User.Run()", "U.cs::V2.Base.Run()") in overrides
    assert ("U.cs::User.Run()", "U.cs::Base.Run()") not in overrides


def test_csharp_local_function_parent_in_second_namespace() -> None:
    src = ("namespace V1 { class A { void M() { void L() { } L(); } } }\n"
           "namespace V2 { class A { void M() { void L() { } L(); } } }\n")
    cs = extract_source(src, "A.cs")
    assert cs.parents == {"A.M().L()": "A.M()", "V2.A.M().L()": "V2.A.M()"}
    assert cs.function_nodes == {"A.M().L()", "V2.A.M().L()"}


def test_interpolated_verbatim_string_in_either_order() -> None:
    for prefix in ('$@"', '@$"'):
        data = (f'var s = {prefix}\n#if X\n";\n').encode()
        # `#if X` nằm trong chuỗi: không phải chỉ thị nên không bị xoá trắng.
        assert b"#if X" in first_branch(data), prefix
