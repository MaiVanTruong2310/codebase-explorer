"""Hạn phiên tuyệt đối `session_ttl_days` (mặc định 3 ngày, auth/sessions.py): quá hạn phải
đăng nhập lại, kể cả phiên tạo khi hạn còn 30 ngày; tài khoản bật xác thực 2 lớp phải nhập mã
lại."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_auth_api import register
from test_mfa_api import Clock, clock, enable_mfa, login, mfa_key  # noqa: F401  (fixture)

from explorer.auth.sessions import COOKIE_NAME
from explorer.core.config import get_settings
from explorer.store.models import AuthSession


def _age_sessions(session: Session, days: float) -> None:
    """Lùi `created_at` của mọi phiên; `expires_at` đặt xa như phiên 30 ngày của bản cũ."""
    t = datetime.now(UTC)
    session.execute(update(AuthSession).values(created_at=t - timedelta(days=days),
                                               expires_at=t + timedelta(days=27)))
    session.commit()


def test_default_lifetime_is_three_days(app_factory: Callable[[], TestClient],
                                        no_fallback: None) -> None:
    assert get_settings().session_ttl_days == 3
    c = app_factory()
    register(c)
    cookie = c.cookies.jar
    max_age = next(x.expires for x in cookie if x.name == COOKIE_NAME)
    assert max_age is not None
    left = datetime.fromtimestamp(max_age, UTC) - datetime.now(UTC)
    assert timedelta(days=2, hours=23) < left <= timedelta(days=3)


def test_session_older_than_limit_is_rejected(app_factory: Callable[[], TestClient],
                                              no_fallback: None, session: Session) -> None:
    c = app_factory()
    register(c)
    _age_sessions(session, 2.9)
    assert c.get("/api/me").status_code == 200
    assert len(c.get("/api/me/sessions").json()) == 1

    _age_sessions(session, 3.1)  # expires_at còn 27 ngày nhưng đã quá 3 ngày từ lúc đăng nhập
    assert c.get("/api/me").status_code == 401


def test_mfa_required_again_after_expiry(app_factory: Callable[[], TestClient],
                                         no_fallback: None, mfa_key: None,  # noqa: F811
                                         clock: Clock,  # noqa: F811
                                         session: Session) -> None:
    c = app_factory()
    register(c)
    secret, _codes = enable_mfa(c, clock)
    assert c.get("/api/me").status_code == 200  # phiên đang dùng khi bật MFA vẫn giữ

    _age_sessions(session, 3.1)
    assert c.get("/api/me").status_code == 401

    res = login(c)
    assert res.status_code == 200 and res.json()["mfa_required"] is True
    assert c.get("/api/me").status_code == 401  # chưa nhập mã thì chưa có phiên
    ok = c.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert ok.status_code == 200, ok.text
    assert c.get("/api/me").status_code == 200
