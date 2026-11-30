"""Đăng nhập khu Operator trên web: mật khẩu + mã TOTP, phiên cookie (ops/operator_auth.py).

Đồng hồ của auth/mfa.py được thay bằng đồng hồ giả để chọn đúng bước thời gian của mã và để
thử hết thời gian chờ của phiên.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from explorer.auth import mfa
from explorer.core.config import get_settings
from explorer.ops import operator_auth
from explorer.ops.keys import hash_key
from explorer.store.models import AuditEvent

LOGIN = "operator@codebase.vn"
PASSWORD = "mat-khau-operator-rat-dai-!@#$"
KEY = "khoa-operator-dung-cho-test-1234567890"


@dataclass
class Clock:
    at: datetime

    def tick(self, seconds: int = mfa.TOTP_PERIOD) -> None:
        self.at += timedelta(seconds=seconds)


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock(datetime.now(UTC))
    monkeypatch.setattr(mfa, "now_utc", lambda: fake.at)
    return fake


@pytest.fixture()
def account(monkeypatch: pytest.MonkeyPatch) -> str:
    """Cấu hình tài khoản Operator; trả secret TOTP để test sinh mã."""
    acc = operator_auth.new_account(LOGIN, PASSWORD)
    settings = get_settings()
    monkeypatch.setattr(settings, "ops_login", acc.login)
    monkeypatch.setattr(settings, "ops_password_hash", SecretStr(acc.password_hash))
    monkeypatch.setattr(settings, "ops_totp_secret", SecretStr(acc.totp_secret))
    monkeypatch.setattr(settings, "ops_key_sha256", "")
    return acc.totp_secret


def code_at(secret: str, clock: Clock) -> str:
    return mfa.totp_at(secret, mfa.time_step(clock.at))


def login(c: TestClient, code: str, password: str = PASSWORD,
          name: str = LOGIN) -> int:
    res = c.post("/api/ops/session", json={"login": name, "password": password, "code": code})
    return res.status_code


def test_hidden_when_not_configured(app_factory: Callable[[], TestClient],
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    for field in ("ops_password_hash", "ops_totp_secret"):
        monkeypatch.setattr(settings, field, SecretStr(""))
    monkeypatch.setattr(settings, "ops_login", "")
    monkeypatch.setattr(settings, "ops_key_sha256", "")
    c = app_factory()
    assert c.get("/api/ops/session").status_code == 404
    assert login(c, "123456") == 404
    assert c.get("/api/ops/maintenance").status_code == 404


def test_login_requires_password_and_code(app_factory: Callable[[], TestClient],
                                          account: str, clock: Clock,
                                          session: Session) -> None:
    c = app_factory()
    assert c.get("/api/ops/session").status_code == 401
    assert c.get("/api/ops/maintenance").status_code == 401
    good = code_at(account, clock)
    assert login(c, "000000") == 401  # sai mã
    assert login(c, good, password="sai-mat-khau-operator") == 401  # sai mật khẩu
    assert login(c, good, name="ai-do@khac.vn") == 401  # sai tên
    assert login(c, good, name=LOGIN.upper()) == 200  # tên không phân biệt hoa thường
    assert c.cookies.get(operator_auth.COOKIE_NAME)
    me = c.get("/api/ops/session")
    assert me.status_code == 200 and me.json()["login"] == LOGIN
    assert c.get("/api/ops/maintenance").status_code == 200
    assert c.put("/api/ops/maintenance", json={"enabled": False}).status_code == 200

    # Mã vừa dùng không đăng nhập lại được ở trình duyệt khác.
    other = app_factory()
    assert login(other, good) == 401
    clock.tick()
    assert login(other, code_at(account, clock)) == 200

    # Đăng xuất thu hồi phiên ở máy chủ.
    assert c.delete("/api/ops/session").status_code == 204
    assert c.get("/api/ops/session").status_code == 401
    assert c.get("/api/ops/maintenance").status_code == 401
    assert other.get("/api/ops/session").status_code == 200  # phiên khác vẫn còn

    actions = list(session.scalars(select(AuditEvent.action)
                                   .where(AuditEvent.action.like("platform.operator%"))))
    assert actions.count("platform.operator_login") == 2
    assert actions.count("platform.operator_login_failed") == 4
    assert actions.count("platform.operator_logout") == 1


def test_session_idle_and_max_age(app_factory: Callable[[], TestClient], account: str,
                                  clock: Clock) -> None:
    c = app_factory()
    assert login(c, code_at(account, clock)) == 200
    clock.tick(int(operator_auth.SESSION_IDLE.total_seconds()) - 60)
    assert c.get("/api/ops/session").status_code == 200  # còn trong thời gian chờ, gia hạn
    clock.tick(int(operator_auth.SESSION_IDLE.total_seconds()) - 60)
    assert c.get("/api/ops/session").status_code == 200
    clock.tick(int(operator_auth.SESSION_IDLE.total_seconds()) + 1)
    assert c.get("/api/ops/session").status_code == 401  # quá thời gian chờ

    d = app_factory()
    clock.tick()
    assert login(d, code_at(account, clock)) == 200
    step = int(operator_auth.SESSION_IDLE.total_seconds()) - 60
    for _ in range(int(operator_auth.SESSION_MAX.total_seconds()) // step + 2):
        clock.tick(step)
        if d.get("/api/ops/session").status_code != 200:
            break
    assert d.get("/api/ops/session").status_code == 401  # quá thời gian tối đa


def test_rate_limit_and_ops_key(app_factory: Callable[[], TestClient], account: str,
                                clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # Script vẫn dùng khoá X-Ops-Key (không qua web), độc lập với tài khoản web.
    monkeypatch.setattr(get_settings(), "ops_key_sha256", hash_key(KEY))
    script = app_factory()
    assert script.get("/api/ops/maintenance", headers={"X-Ops-Key": KEY}).status_code == 200
    assert script.get("/api/ops/maintenance").status_code == 401  # không khoá, không phiên

    c = app_factory()
    for _ in range(get_settings().login_max_failures):
        assert login(c, "000000") == 401
    assert login(c, code_at(account, clock)) == 429  # khoá theo IP, kể cả mã đúng
    assert c.get("/api/ops/session").status_code == 401


def test_new_account_rules() -> None:
    with pytest.raises(ValueError):
        operator_auth.new_account(LOGIN, "ngan-qua")
    with pytest.raises(ValueError):
        operator_auth.new_account("  ", PASSWORD)
    acc = operator_auth.new_account(" Operator@Codebase.VN ", PASSWORD)
    assert acc.login == LOGIN
    assert acc.password_hash.startswith("$argon2id$") and PASSWORD not in acc.password_hash
    assert acc.otpauth_uri.startswith("otpauth://totp/") and acc.totp_secret in acc.otpauth_uri
