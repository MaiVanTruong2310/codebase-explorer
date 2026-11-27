"""Lớp bảo vệ khi triển khai: tắt trang tài liệu API, Cache-Control cho /api, che mã OAuth
trong log truy cập, tắt prepared statement khi dùng pooler transaction (api/hardening.py,
core/config.py, store/db.py). Không cần DB."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from explorer.api.hardening import RedactQueryFilter, redact_query
from explorer.api.main import create_app
from explorer.core.config import Settings, get_settings
from explorer.store.db import connect_args_for, make_engine


def test_redact_query_hides_oauth_values() -> None:
    path = "/api/auth/github/callback?code=b7265492&iss=https%3A%2F%2Fgithub.com&state=Hj5"
    assert redact_query(path) == ("/api/auth/github/callback?code=***"
                                  "&iss=https%3A%2F%2Fgithub.com&state=***")
    assert redact_query("/api/repos?node=a.py::code") == "/api/repos?node=a.py::code"
    assert redact_query("/api/x?zipcode=1&token=t") == "/api/x?zipcode=1&token=***"


def test_filter_rewrites_uvicorn_access_args() -> None:
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0,
                               '%s - "%s %s HTTP/%s" %d', None, None)
    record.args = ("1.2.3.4:0", "GET", "/api/auth/google/callback?code=abc&state=xyz", "1.1",
                   302)
    assert RedactQueryFilter().filter(record)
    assert "abc" not in record.getMessage() and "xyz" not in record.getMessage()
    assert "code=***" in record.getMessage()


@pytest.mark.parametrize(("base", "override", "expected"), [
    ("http://localhost:5173", None, True),
    ("http://127.0.0.1:5173", None, True),
    ("https://codebase-explorer-app.vercel.app", None, False),
    ("https://codebase-explorer-app.vercel.app", True, True),
    ("http://localhost:5173", False, False),
])
def test_docs_enabled_only_locally(base: str, override: bool | None, expected: bool) -> None:
    assert Settings(app_base_url=base, api_docs_enabled=override).docs_enabled is expected


def _client(monkeypatch: pytest.MonkeyPatch, base: str) -> TestClient:
    monkeypatch.setattr(get_settings(), "app_base_url", base)
    monkeypatch.setattr(get_settings(), "api_docs_enabled", None)
    return TestClient(create_app())  # không vào context: lifespan (kết nối DB) không chạy


def test_production_hides_docs_and_sets_no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(monkeypatch, "https://codebase-explorer-app.vercel.app")
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404
    res = c.get("/api/health")
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    # Phản hồi bị middleware Origin chặn cũng có no-store.
    blocked = c.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
    assert blocked.status_code == 403 and blocked.headers["cache-control"] == "no-store"


def test_local_keeps_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(monkeypatch, "http://localhost:5173")
    assert c.get("/docs").status_code == 200
    assert c.get("/openapi.json").status_code == 200


def test_transaction_pooler_disables_prepared_statements() -> None:
    pooled = "postgresql+psycopg://u:p@aws-0-x.pooler.supabase.com:6543/postgres"
    session = "postgresql+psycopg://u:p@aws-0-x.pooler.supabase.com:5432/postgres"
    assert connect_args_for(pooled) == {"prepare_threshold": None}
    assert connect_args_for(session) == {}
    make_engine(pooled).dispose()  # tạo engine được (chưa kết nối)
