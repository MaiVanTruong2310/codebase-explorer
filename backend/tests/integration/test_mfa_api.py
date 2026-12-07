"""Xác thực 2 lớp qua API: bật, đăng nhập có mã, mã khôi phục, tắt, GitHub, thiếu khoá.

Đồng hồ của auth/mfa.py được thay bằng đồng hồ giả để chọn đúng bước thời gian của mã (một
mã chỉ dùng được một lần, nên mỗi lần nhập mã đúng phải sang bước mới).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

# TestClient của Starlette dùng httpx2 khi gói này có mặt (SDK mcp kéo theo), nên phản
# hồi của nó là httpx2.Response.
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_api import (  # noqa: F401  (github là fixture)
    PASSWORD,
    FakeGitHub,
    _location,
    github,
    github_flow,
    register,
)

from explorer.auth import mfa
from explorer.auth.sessions import COOKIE_NAME
from explorer.core.config import get_settings
from explorer.store.models import AuditEvent, UserMfa


@dataclass
class Clock:
    at: datetime

    def tick(self) -> None:
        self.at += timedelta(seconds=mfa.TOTP_PERIOD)

    def code(self, secret: str) -> str:
        return mfa.totp_at(secret, mfa.time_step(self.at))


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock(datetime.now(UTC))
    monkeypatch.setattr(mfa, "now_utc", lambda: fake.at)
    return fake


@pytest.fixture()
def mfa_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "mfa_encryption_key",
                        SecretStr(mfa.new_encryption_key()))


def login(c: TestClient, email: str = "admin@acme.vn") -> httpx2.Response:
    return c.post("/api/auth/login", json={"email": email, "password": PASSWORD})


def enable_mfa(c: TestClient, clock: Clock) -> tuple[str, list[str]]:
    setup = c.post("/api/me/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200, setup.text
    body: dict[str, Any] = setup.json()
    assert body["otpauth_uri"].startswith("otpauth://totp/")
    assert body["qr_svg"].startswith("data:image/svg+xml")
    res = c.post("/api/me/mfa/enable", json={"code": clock.code(body["secret"])})
    assert res.status_code == 200, res.text
    codes: list[str] = res.json()["codes"]
    clock.tick()
    return body["secret"], codes


def mail_kinds(c: TestClient) -> list[str]:
    return [m.kind for m in c.app.state.mailer.outbox]  # type: ignore[attr-defined]


def test_enable_login_recovery_disable(app_factory: Callable[[], TestClient],
                                       no_fallback: None, mfa_key: None, clock: Clock,
                                       session: Session) -> None:
    c = app_factory()
    register(c)
    other = app_factory()
    assert login(other).status_code == 200  # phiên khác, sẽ bị đăng xuất khi bật MFA

    st = c.get("/api/me/mfa").json()
    assert st == {"enabled": False, "enabled_at": None, "recovery_codes_left": 0,
                  "available": True}
    assert c.post("/api/me/mfa/setup", json={}).status_code == 400  # thiếu mật khẩu
    setup = c.post("/api/me/mfa/setup", json={"password": PASSWORD}).json()
    assert c.post("/api/me/mfa/enable", json={"code": "000000"}).status_code == 400
    assert c.get("/api/me").json()["mfa_enabled"] is False
    res = c.post("/api/me/mfa/enable", json={"code": clock.code(setup["secret"])})
    assert res.status_code == 200, res.text
    codes = res.json()["codes"]
    assert len(codes) == mfa.RECOVERY_CODE_COUNT and len(set(codes)) == len(codes)
    secret = setup["secret"]
    assert c.get("/api/me").json()["mfa_enabled"] is True
    assert c.get("/api/me/mfa").json()["recovery_codes_left"] == mfa.RECOVERY_CODE_COUNT
    assert other.get("/api/me").status_code == 401
    assert "mfa_enabled" in mail_kinds(c)
    # Đã bật rồi thì không thiết lập lại được, phải tắt trước.
    again = c.post("/api/me/mfa/setup", json={"password": PASSWORD})
    assert again.status_code == 409 and again.json()["code"] == "mfa_already_enabled"

    # Đăng nhập mật khẩu: chưa có phiên, chờ mã.
    b = app_factory()
    first = login(b)
    assert first.status_code == 200 and first.json()["mfa_required"] is True
    assert not b.cookies.get(COOKIE_NAME) and b.get("/api/me").status_code == 401
    assert b.post("/api/auth/mfa/verify", json={"code": "123"}).status_code == 400
    # Mã vừa dùng để bật MFA không dùng lại được.
    replay = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert replay.status_code == 400
    clock.tick()
    ok = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert ok.status_code == 200 and ok.json()["mfa_enabled"] is True
    assert b.get("/api/me").status_code == 200
    # Bước chờ đã dùng, không đổi lấy phiên thứ hai được.
    clock.tick()
    assert b.post("/api/auth/mfa/verify",
                  json={"code": clock.code(secret)}).status_code == 401

    # Mã khôi phục: dùng được một lần, có thư báo.
    r1 = app_factory()
    assert login(r1).json()["mfa_required"] is True
    used = r1.post("/api/auth/mfa/verify", json={"recovery_code": codes[0].lower()})
    assert used.status_code == 200, used.text
    assert "mfa_recovery_used" in mail_kinds(c)
    r2 = app_factory()
    login(r2)
    assert r2.post("/api/auth/mfa/verify",
                   json={"recovery_code": codes[0]}).status_code == 400
    assert c.get("/api/me/mfa").json()["recovery_codes_left"] == mfa.RECOVERY_CODE_COUNT - 1

    # Sinh lại mã khôi phục: bộ cũ hết hiệu lực.
    clock.tick()
    fresh = c.post("/api/me/mfa/recovery-codes", json={"code": clock.code(secret)})
    assert fresh.status_code == 200
    r3 = app_factory()
    login(r3)
    assert r3.post("/api/auth/mfa/verify",
                   json={"recovery_code": codes[1]}).status_code == 400

    # Tắt: cần mật khẩu và mã.
    clock.tick()
    wrong = c.post("/api/me/mfa/disable",
                   json={"code": clock.code(secret), "password": "sai-mat-khau"})
    assert wrong.status_code == 400
    off = c.post("/api/me/mfa/disable",
                 json={"code": clock.code(secret), "password": PASSWORD})
    assert off.status_code == 204, off.text
    assert c.get("/api/me").json()["mfa_enabled"] is False
    assert "mfa_disabled" in mail_kinds(c)
    plain = app_factory()
    assert login(plain).json().get("mfa_required") is None  # đăng nhập thẳng như cũ

    actions = set(session.scalars(select(AuditEvent.action)))
    assert {"account.mfa_enabled", "account.mfa_recovery_used",
            "account.mfa_recovery_regenerated", "account.mfa_disabled"} <= actions


def test_challenge_locked_after_failures(app_factory: Callable[[], TestClient],
                                         no_fallback: None, mfa_key: None, clock: Clock,
                                         session: Session) -> None:
    c = app_factory()
    register(c)
    secret, _codes = enable_mfa(c, clock)
    b = app_factory()
    login(b)
    for _ in range(mfa.CHALLENGE_MAX_ATTEMPTS - 1):
        assert b.post("/api/auth/mfa/verify", json={"code": "000000"}).status_code == 400
    last = b.post("/api/auth/mfa/verify", json={"code": "000000"})
    assert last.status_code == 401 and last.json()["detail"] == "mfa_challenge_expired"
    # Bước chờ đã huỷ: mã đúng cũng không dùng được, phải đăng nhập lại.
    assert b.post("/api/auth/mfa/verify",
                  json={"code": clock.code(secret)}).status_code == 401
    assert b.get("/api/me").status_code == 401
    assert session.scalar(select(AuditEvent.id)
                          .where(AuditEvent.action == "account.mfa_challenge_locked"))
    # Không có cookie bước chờ thì cũng 401.
    assert app_factory().post("/api/auth/mfa/verify",
                              json={"code": "123456"}).status_code == 401


def test_challenge_expires(app_factory: Callable[[], TestClient], no_fallback: None,
                           mfa_key: None, clock: Clock) -> None:
    c = app_factory()
    register(c)
    secret, _codes = enable_mfa(c, clock)
    b = app_factory()
    login(b)
    clock.at += mfa.CHALLENGE_TTL + timedelta(seconds=1)
    res = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert res.status_code == 401


def test_github_login_requires_mfa(app_factory: Callable[[], TestClient],
                                   github: FakeGitHub,  # noqa: F811  (fixture import ở trên)
                                   no_fallback: None, mfa_key: None, clock: Clock) -> None:
    github.add("g1", 2001, "binh", [("binh@acme.vn", True)])
    c = app_factory()
    _location(github_flow(c, "g1"))
    # Tài khoản chỉ có GitHub: không có mật khẩu, phiên vừa đăng nhập nên được bật MFA.
    setup = c.post("/api/me/mfa/setup", json={})
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert c.post("/api/me/mfa/enable",
                  json={"code": clock.code(secret)}).status_code == 200
    clock.tick()

    b = app_factory()
    loc = _location(github_flow(b, "g1"))
    assert loc.path == "/login" and loc.params["mfa"] == "github"
    assert b.get("/api/me").status_code == 401  # chưa có phiên
    ok = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert ok.status_code == 200 and ok.json()["github_login"] == "binh"


def test_test_account_and_missing_key(app_factory: Callable[[], TestClient],
                                      monkeypatch: pytest.MonkeyPatch, session: Session) -> None:
    from explorer.store.seed import ensure_dev_account
    ensure_dev_account(session)
    session.commit()
    c = app_factory()
    # Tài khoản test (không có cookie) không bật được MFA.
    assert c.post("/api/me/mfa/setup", json={}).status_code == 400

    monkeypatch.setattr(get_settings(), "dev_auth_fallback", False)
    monkeypatch.setattr(get_settings(), "mfa_encryption_key", SecretStr(""))
    d = app_factory()
    register(d, email="khoa@acme.vn")
    assert d.get("/api/me/mfa").json()["available"] is False
    res = d.post("/api/me/mfa/setup", json={"password": PASSWORD})
    assert res.status_code == 503 and res.json()["code"] == "mfa_unavailable"


def test_claim_strips_squatters_mfa_and_linked_identities(
        app_factory: Callable[[], TestClient], github: FakeGitHub,  # noqa: F811
        no_fallback: None, mfa_key: None, clock: Clock, session: Session) -> None:
    """Kẻ đăng ký trước bằng email của người khác bật MFA và liên kết GitHub của mình. Chủ thật
    đăng nhập GitHub (email đã xác minh) nhận lại tài khoản: MFA, mã khôi phục và danh tính của
    kẻ đó đều bị gỡ, nếu không chủ thật bị khoá bởi mã TOTP của kẻ chiếm chỗ và kẻ đó vẫn đăng
    nhập được bằng GitHub của mình."""
    squatter = app_factory()
    squat = register(squatter, email="chu-that@example.com", company="Chiếm chỗ")
    assert squat["email_verified"] is False
    _secret, _codes = enable_mfa(squatter, clock)
    github.add("atk", 6001, "ke-xau", [("ke-xau@example.com", True)])
    assert _location(github_flow(squatter, "atk", mode="link")).params["github"] == "linked"

    github.add("own", 6002, "chu-that", [("chu-that@example.com", True)])
    owner = app_factory()
    # Không còn bước nhập mã của kẻ chiếm chỗ: vào thẳng, không qua trang MFA.
    assert _location(github_flow(owner, "own")).path == "/welcome"
    me = owner.get("/api/me").json()
    assert me["id"] == squat["id"] and me["email_verified"] is True
    assert me["mfa_enabled"] is False and me["github_login"] == "chu-that"
    assert squatter.get("/api/me").status_code == 401

    # GitHub của kẻ chiếm chỗ không còn mở được tài khoản này: nó bị coi là danh tính mới.
    attacker = app_factory()
    _location(github_flow(attacker, "atk"))
    assert attacker.get("/api/me").json()["id"] != squat["id"]

    session.expire_all()
    left = session.scalars(select(UserMfa).where(
        UserMfa.user_id == uuid.UUID(squat["id"]))).all()
    assert left == []


def test_password_change_cancels_pending_mfa_challenge(
        app_factory: Callable[[], TestClient], no_fallback: None, mfa_key: None,
        clock: Clock) -> None:
    """Bước chờ MFA tạo trước lúc đổi mật khẩu không được hoàn tất để mở phiên mới."""
    c = app_factory()
    register(c)
    secret, _codes = enable_mfa(c, clock)
    b = app_factory()
    assert login(b).json()["mfa_required"] is True  # bước chờ đang mở, cookie nằm ở b
    changed = c.post("/api/me/password", json={"current_password": PASSWORD,
                                               "new_password": "mat-khau-moi-123"})
    assert changed.status_code == 204, changed.text
    res = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert res.status_code == 401, res.text
    assert b.get("/api/me").status_code == 401


def test_oauth_invite_waits_for_mfa(app_factory: Callable[[], TestClient],
                                    github: FakeGitHub,  # noqa: F811
                                    no_fallback: None, mfa_key: None, clock: Clock) -> None:
    """Tài khoản bật MFA nhận lời mời qua GitHub: chưa thêm vào workspace chỉ với yếu tố thứ
    nhất; link mời được mở lại sau khi qua bước nhập mã."""
    admin = app_factory()
    register(admin)
    token = admin.post("/api/admin/invites",
                       json={"email": "dev@acme.vn"}).json()["link"].rsplit("/", 1)[1]
    github.add("d1", 3001, "dev", [("dev@acme.vn", True)])
    c = app_factory()
    _location(github_flow(c, "d1"))  # tạo tài khoản bằng GitHub, chưa nhận lời mời
    setup = c.post("/api/me/mfa/setup", json={})
    secret = setup.json()["secret"]
    assert c.post("/api/me/mfa/enable", json={"code": clock.code(secret)}).status_code == 200
    clock.tick()

    b = app_factory()
    loc = _location(github_flow(b, "d1", invite=token))
    assert loc.path == "/login" and loc.params["mfa"] == "github"
    assert loc.params["invite"] == "after_mfa"
    ok = b.post("/api/auth/mfa/verify", json={"code": clock.code(secret)})
    assert ok.status_code == 200, ok.text
    assert ok.json()["tenant_id"] is None  # chưa vào workspace nào
    assert b.get(f"/api/invites/{token}").status_code == 200  # lời mời vẫn còn hiệu lực

