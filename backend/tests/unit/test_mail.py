"""Bộ gửi email (mail/sender.py) và mẫu thư (mail/templates.py). Resend được giả lập bằng
httpx.MockTransport; test không gọi dịch vụ thật."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from explorer.core.config import Settings
from explorer.mail import LogMailer, ResendMailer, make_mailer, templates
from explorer.mail.sender import OUTBOX_LIMIT

MSG = templates.verify_email("an@x.vn", "An", "https://app.test/verify-email?token=abc", 24)


def test_resend_mailer_posts_message() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "e1"})

    mailer = ResendMailer(SecretStr("re_test_key"), "CE <noreply@ce.test>",
                          transport=httpx.MockTransport(handler))
    assert mailer.send(MSG) is True
    req = seen[0]
    assert str(req.url) == "https://api.resend.com/emails"
    assert req.headers["authorization"] == "Bearer re_test_key"
    body = json.loads(req.content)
    assert body["to"] == ["an@x.vn"] and body["from"] == "CE <noreply@ce.test>"
    assert "token=abc" in body["text"] and body["tags"] == [
        {"name": "kind", "value": "verify_email"}]


def test_resend_mailer_retries_transient_errors_with_same_idempotency_key(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("explorer.mail.sender.RETRY_DELAY_SECONDS", 0.0)
    seen: list[httpx.Request] = []

    def flaky(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(503, json={"message": "unavailable"})
        return httpx.Response(200, json={"id": "e1"})

    mailer = ResendMailer(SecretStr("re_k"), "x@y.z", transport=httpx.MockTransport(flaky))
    assert mailer.send(MSG) is True
    assert len(seen) == 2
    keys = {r.headers["idempotency-key"] for r in seen}
    assert len(keys) == 1  # lần thử lại không gửi trùng thư


def test_resend_mailer_does_not_retry_permanent_errors() -> None:
    seen: list[httpx.Request] = []

    def forbidden(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(403, json={"message": "only your own email address"})

    mailer = ResendMailer(SecretStr("re_k"), "x@y.z", transport=httpx.MockTransport(forbidden))
    assert mailer.send(MSG) is False
    assert len(seen) == 1


def test_log_mailer_outbox_is_bounded() -> None:
    mailer = LogMailer()
    for _ in range(OUTBOX_LIMIT + 50):
        mailer.send(MSG)
    assert len(mailer.outbox) == OUTBOX_LIMIT


def test_resend_mailer_reports_failure_without_raising(
        caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("explorer.mail.sender.RETRY_DELAY_SECONDS", 0.0)

    def rejected(_r: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "domain is not verified"})

    def broken(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    for handler in (rejected, broken):
        mailer = ResendMailer(SecretStr("re_secret_value"), "x@y.z",
                              transport=httpx.MockTransport(handler))
        assert mailer.send(MSG) is False
    assert "re_secret_value" not in caplog.text  # không ghi khoá ra log


def test_make_mailer_choices() -> None:
    local = make_mailer(Settings(email_backend="log", app_base_url="http://localhost:5173"))
    assert isinstance(local, LogMailer) and local.show_content
    deployed = make_mailer(Settings(email_backend="log",
                                    app_base_url="https://app.example.com"))
    assert isinstance(deployed, LogMailer) and not deployed.show_content
    assert isinstance(make_mailer(Settings(email_backend="resend",
                                           resend_api_key=SecretStr("re_x"))), ResendMailer)
    with pytest.raises(RuntimeError):
        make_mailer(Settings(email_backend="resend", resend_api_key=SecretStr("")))
    with pytest.raises(RuntimeError):
        make_mailer(Settings(email_backend="smtp"))


def test_deployed_log_mailer_does_not_log_links(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    LogMailer(show_content=False).send(MSG)
    assert "token=abc" not in caplog.text
    LogMailer(show_content=True).send(MSG)
    assert "token=abc" in caplog.text


def test_templates_escape_user_input() -> None:
    msg = templates.invite("d@x.vn", "<script>", "A\nB <i>", "developer", "https://l", 7)
    assert "<script>" not in msg.html and "&lt;script&gt;" in msg.html
    assert "\n" not in msg.subject


def test_notification_templates_escape_and_label_roles() -> None:
    link = "https://app.test/console"
    changed = templates.role_changed("a@x.vn", "<b>WS</b>", "developer", "read_only",
                                     "<img src=x>", link)
    assert "<b>WS</b>" not in changed.html and "&lt;b&gt;WS&lt;/b&gt;" in changed.html
    assert "<img src=x>" not in changed.html
    assert "Developer" in changed.text and "Read-only" in changed.text
    assert changed.kind == "member_role_changed"
    for msg in (templates.member_deactivated("a@x.vn", "WS", "", link),
                templates.member_removed("a@x.vn", "WS", "", link)):
        assert "Một quản trị viên" in msg.text and link in msg.text
    pw = templates.password_changed("a@x.vn", "", True, "https://app.test/forgot-password")
    assert "đặt lại qua link" in pw.text and pw.kind == "password_changed"


def test_templates_use_zerosalary_theme() -> None:
    assert "ZeroSalary" in MSG.html and "Codebase Explorer" in MSG.html
    assert "/email/logo.png" in MSG.html and "<!doctype html>" in MSG.html
    assert "ZeroSalary" in MSG.text  # chữ ký ở bản chữ thường
    assert "token=abc" in MSG.html and "token=abc" in MSG.text


def test_every_template_has_single_line_subject_and_escapes_workspace() -> None:
    link = "https://app.test/x"
    evil = "Evil\r\nBcc: x@y.z <b>"
    msgs = [templates.invite("a@x.vn", "A", evil, "admin", link, 7),
            templates.role_changed("a@x.vn", evil, "admin", "developer", "A", link),
            templates.member_deactivated("a@x.vn", evil, "A", link),
            templates.member_removed("a@x.vn", evil, "A", link)]
    for msg in msgs:
        assert "\n" not in msg.subject and "\r" not in msg.subject
        assert "<b>" not in msg.html


def test_ttl_is_shown_in_natural_units() -> None:
    assert "1 giờ" in templates.reset_password("a@x.vn", "", "https://l", 60).text
    assert "45 phút" in templates.reset_password("a@x.vn", "", "https://l", 45).text
    assert "1 ngày" in templates.verify_email("a@x.vn", "", "https://l", 24).text
