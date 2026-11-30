"""Chế độ bảo trì (ops/maintenance.py, api/maintenance_gate.py, api/routers/ops.py)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import register

from explorer.core.config import get_settings
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent

KEY = "khoa-operator-dung-cho-test-1234567890"
HEADERS = {"X-Ops-Key": KEY}


@pytest.fixture()
def ops_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))


def _set(c: TestClient, enabled: bool, **extra: object) -> dict[str, object]:
    res = c.put("/api/ops/maintenance", headers=HEADERS, json={"enabled": enabled, **extra})
    assert res.status_code == 200, res.text
    body: dict[str, object] = res.json()
    return body


def test_ops_api_hidden_without_key(app_factory: Callable[[], TestClient],
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ops_key_sha256", "")
    c = app_factory()
    assert c.get("/api/ops/maintenance", headers=HEADERS).status_code == 404
    assert c.put("/api/ops/maintenance", headers=HEADERS,
                 json={"enabled": True}).status_code == 404
    assert c.get("/api/maintenance").json()["enabled"] is False


def test_wrong_key_rejected_and_rate_limited(app_factory: Callable[[], TestClient],
                                             ops_key: None) -> None:
    c = app_factory()
    # Thiếu header (ví dụ trang web khi phiên Operator đã hết) trả 401 nhưng không bị đếm là
    # dò khoá, để Operator không tự khoá IP của mình khỏi trang đăng nhập.
    assert c.get("/api/ops/maintenance").status_code == 401
    for _ in range(get_settings().login_max_failures):
        assert c.get("/api/ops/maintenance",
                     headers={"X-Ops-Key": "sai"}).status_code == 401
    # Hết lượt: kể cả khoá đúng cũng bị chặn tạm thời theo IP.
    assert c.get("/api/ops/maintenance", headers=HEADERS).status_code == 429


def test_maintenance_blocks_users_until_disabled(app_factory: Callable[[], TestClient],
                                                 no_fallback: None, ops_key: None,
                                                 session: Session) -> None:
    user = app_factory()
    register(user, email="an@acme.vn")
    operator = app_factory()
    assert operator.get("/api/ops/maintenance", headers=HEADERS).json()["enabled"] is False

    on = _set(operator, True, message="Nâng cấp đồ thị", ends_at="2026-12-01T10:00:00+07:00")
    assert on["enabled"] is True and on["message"] == "Nâng cấp đồ thị"

    # Người dùng đang đăng nhập và người mới đăng nhập đều nhận 503 bảo trì.
    res = user.get("/api/me")
    assert res.status_code == 503 and res.json()["code"] == "maintenance"
    assert res.json()["message"] == "Nâng cấp đồ thị"
    assert res.headers["retry-after"] == "60"
    login = app_factory().post("/api/auth/login",
                               json={"email": "an@acme.vn", "password": "x"})
    assert login.status_code == 503
    # Vẫn chạy: health, trạng thái bảo trì công khai, API Operator.
    assert user.get("/api/health").status_code == 200
    public = user.get("/api/maintenance").json()
    assert public["enabled"] is True and public["ends_at"] is not None
    assert public.get("updated_at") is None  # bản công khai không lộ thời điểm cập nhật

    off = _set(operator, False)
    assert off["enabled"] is False
    assert user.get("/api/me").status_code == 200

    events = session.scalars(select(AuditEvent).where(AuditEvent.action.like("platform.%"))
                             .order_by(AuditEvent.created_at)).all()
    assert [e.action for e in events] == ["platform.maintenance_enabled",
                                          "platform.maintenance_disabled"]
    assert all(e.tenant_id is None and e.actor_user_id is None for e in events)


def test_empty_message_uses_default(app_factory: Callable[[], TestClient],
                                    ops_key: None) -> None:
    c = app_factory()
    body = _set(c, True, message="   ")
    assert isinstance(body["message"], str) and "bảo trì" in body["message"]
    assert c.put("/api/ops/maintenance", headers=HEADERS,
                 json={"enabled": True, "message": "x" * 501}).status_code == 422
    _set(c, False)
