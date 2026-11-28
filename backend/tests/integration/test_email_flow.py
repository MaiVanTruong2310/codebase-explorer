"""Xác minh email, quên / đặt lại mật khẩu, gửi lời mời qua email và chặn chiếm lời mời bằng
email chưa xác minh (auth/email_flow.py). Thư được giữ trong LogMailer.outbox; test lấy link
trong thư rồi "bấm" như người dùng."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from test_auth_api import PASSWORD, register

from explorer.mail import LogMailer, MailMessage

NEW_PASSWORD = "mat-khau-moi-rat-dai-2"


def _outbox(c: TestClient) -> list[MailMessage]:
    mailer = c.app.state.mailer  # type: ignore[attr-defined]
    assert isinstance(mailer, LogMailer)
    return mailer.outbox


def _token(message: MailMessage) -> str:
    match = re.search(r"[?&]token=([A-Za-z0-9_-]+)", message.text)
    assert match, message.text
    return match.group(1)


def _last(c: TestClient, kind: str, to: str) -> MailMessage:
    found = [m for m in _outbox(c) if m.kind == kind and m.to == to]
    assert found, f"không có thư {kind} tới {to}"
    return found[-1]


def test_register_sends_verification_and_link_verifies(
        app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    me = register(c, email="an@acme.vn")
    assert me["email_verified"] is False
    mail = _last(c, "verify_email", "an@acme.vn")
    assert "/verify-email?token=" in mail.text and "Xác minh" in mail.subject

    token = _token(mail)
    # Không cần đăng nhập để bấm link.
    assert app_factory().post("/api/auth/email/verify", json={"token": token}).json() == {
        "email": "an@acme.vn"}
    assert c.get("/api/me").json()["email_verified"] is True
    # Link dùng một lần.
    assert c.post("/api/auth/email/verify", json={"token": token}).status_code == 400
    # Đã xác minh thì không gửi lại.
    assert c.post("/api/me/email/verification").status_code == 409


def test_resend_verification_invalidates_old_link(
        app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    c = app_factory()
    register(c, email="binh@acme.vn")
    old = _token(_last(c, "verify_email", "binh@acme.vn"))
    assert c.post("/api/me/email/verification").status_code == 202
    new = _token(_last(c, "verify_email", "binh@acme.vn"))
    assert new != old
    assert c.post("/api/auth/email/verify", json={"token": old}).status_code == 400
    assert c.post("/api/auth/email/verify", json={"token": new}).status_code == 200


def test_forgot_and_reset_password(app_factory: Callable[[], TestClient],
                                   no_fallback: None) -> None:
    owner = app_factory()
    register(owner, email="chi@acme.vn")
    anon = app_factory()
    before = len(_outbox(anon))
    # Email không có tài khoản: cùng kết quả, không gửi thư.
    assert anon.post("/api/auth/password/forgot",
                     json={"email": "khong-co@acme.vn"}).status_code == 202
    assert len(_outbox(anon)) == before
    assert anon.post("/api/auth/password/forgot",
                     json={"email": "Chi@Acme.vn"}).status_code == 202
    token = _token(_last(anon, "reset_password", "chi@acme.vn"))

    # Mật khẩu yếu bị từ chối, token vẫn dùng được.
    weak = anon.post("/api/auth/password/reset", json={"token": token, "password": "123"})
    assert weak.status_code == 400
    ok = anon.post("/api/auth/password/reset", json={"token": token, "password": NEW_PASSWORD})
    assert ok.status_code == 204
    assert anon.post("/api/auth/password/reset",
                     json={"token": token, "password": NEW_PASSWORD}).status_code == 400

    assert owner.get("/api/me").status_code == 401  # mọi phiên cũ bị thu hồi
    old_login = {"email": "chi@acme.vn", "password": PASSWORD}
    assert app_factory().post("/api/auth/login", json=old_login).status_code == 401
    c = app_factory()
    res = c.post("/api/auth/login", json={"email": "chi@acme.vn", "password": NEW_PASSWORD})
    assert res.status_code == 200
    assert res.json()["email_verified"] is True  # mở được link trong hộp thư = sở hữu email


def test_forgot_password_is_rate_limited(app_factory: Callable[[], TestClient]) -> None:
    c = app_factory()
    codes = [c.post("/api/auth/password/forgot", json={"email": "x@acme.vn"}).status_code
             for _ in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429


def _invite(admin: TestClient, email: str) -> dict[str, Any]:
    res = admin.post("/api/admin/invites", json={"email": email, "role": "developer"})
    assert res.status_code == 201, res.text
    body: dict[str, Any] = res.json()
    return body


def test_invite_is_emailed_and_unverified_account_cannot_join(
        app_factory: Callable[[], TestClient], no_fallback: None) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")
    # Kẻ xấu đăng ký trước bằng email của nạn nhân (chưa xác minh được).
    attacker = app_factory()
    register(attacker, email="nan-nhan@acme.vn", company="Công ty Giả")

    created = _invite(admin, "nan-nhan@acme.vn")
    assert created["email_sent"] is True
    mail = _last(admin, "invite", "nan-nhan@acme.vn")
    assert created["link"] in mail.text and "Acme Việt Nam" in mail.subject

    token = created["link"].rsplit("/", 1)[1]
    res = attacker.post(f"/api/invites/{token}/join")
    assert res.status_code == 403 and res.json()["detail"] == "email_unverified"
    # Chủ thật xác minh được email (chỉ chủ thật đọc được thư) thì mới tham gia.
    attacker.post("/api/me/email/verification")
    verify = _token(_last(attacker, "verify_email", "nan-nhan@acme.vn"))
    assert attacker.post("/api/auth/email/verify", json={"token": verify}).status_code == 200
    assert attacker.post(f"/api/invites/{token}/join").status_code == 200


def test_invite_html_escapes_workspace_name(app_factory: Callable[[], TestClient],
                                            no_fallback: None) -> None:
    admin = app_factory()
    register(admin, email="owner@x.vn", company="<b>Xấu</b>")
    _invite(admin, "dev@x.vn")
    mail = _last(admin, "invite", "dev@x.vn")
    assert "<b>Xấu</b>" not in mail.html and "&lt;b&gt;Xấu&lt;/b&gt;" in mail.html
