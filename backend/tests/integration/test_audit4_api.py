"""Đợt rà soát thứ tư, phần cần DB: quét không giữ giao dịch và có lease, state cài GitHub App
gắn với người bắt đầu, xoá workspace khi còn repo đang quét, gỡ MFA chưa bật, đổi mật khẩu
huỷ link đặt lại cũ, dọn client OAuth còn mã đang chờ, webhook quá lớn."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session
from test_auth_api import PASSWORD, FakeGitHub, register
from test_github_app_api import FakeApp, _location, _user_inst, gh  # noqa: F401
from test_mfa_api import mfa_key  # noqa: F401  (là fixture)

from explorer.analysis.discover import RepoTooLargeError
from explorer.auth import mfa
from explorer.auth.email_flow import RESET, consume_token, issue_token
from explorer.connector import oauth_store
from explorer.store.models import (
    EmailToken,
    Membership,
    Node,
    OAuthClient,
    OAuthCode,
    Repo,
    Tenant,
    User,
)
from explorer.store.seed import ensure_dev_account
from explorer.tenancy import create_repo, dev_context, open_repo
from explorer.worker import scan_orchestrator
from explorer.worker.scan_orchestrator import (
    FAILED,
    SCANNING,
    ScanInProgressError,
    scan_repo,
)

RepoWriter = Callable[[Path, dict[str, str]], Path]
Factory = Callable[[], TestClient]


def _new_repo(session: Session, root: Path) -> Any:
    ensure_dev_account(session)
    ctx = dev_context(session)
    repo = create_repo(session, ctx, "demo", str(root))
    session.commit()
    return open_repo(session, ctx, repo.id)


# --- Quét: giao dịch ngắn và lease ---

def test_scan_holds_no_transaction_while_analyzing(
        session: Session, tmp_path: Path, write_repo: RepoWriter,
        monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_repo(tmp_path / "demo", {"a.py": "def f():\n    return 1\n"})
    scope = _new_repo(session, root)
    seen: list[bool] = []
    original = scan_orchestrator._analyze_source

    def spy(*args: Any) -> Any:
        seen.append(session.in_transaction())
        return original(*args)

    monkeypatch.setattr(scan_orchestrator, "_analyze_source", spy)
    scan_repo(session, scope)
    assert seen == [False]
    assert scope.repo.status == "ready"


def _steal_lease(engine: Engine, repo_id: Any) -> datetime:
    """Giả lập lượt quét khác chiếm repo (lượt này đã chạy quá STALE_AFTER)."""
    stolen = datetime.now(UTC) + timedelta(seconds=5)
    with Session(engine) as other:
        other.execute(update(Repo).where(Repo.id == repo_id)
                      .values(status=SCANNING, scanning_started_at=stolen))
        other.commit()
    return stolen


def test_scan_that_lost_its_lease_writes_nothing(
        session: Session, engine: Engine, tmp_path: Path, write_repo: RepoWriter,
        monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_repo(tmp_path / "demo", {"a.py": "def f():\n    return 1\n"})
    scope = _new_repo(session, root)
    original = scan_orchestrator._analyze_source
    stolen: list[datetime] = []

    def slow(*args: Any) -> Any:
        result = original(*args)
        stolen.append(_steal_lease(engine, scope.repo_id))
        return result

    monkeypatch.setattr(scan_orchestrator, "_analyze_source", slow)
    with pytest.raises(ScanInProgressError):
        scan_repo(session, scope)
    session.expire_all()
    repo = session.get(Repo, scope.repo_id)
    assert repo is not None and repo.status == SCANNING
    assert repo.scanning_started_at == stolen[0]
    assert session.scalar(select(func.count()).select_from(Node)) == 0


def test_failed_scan_that_lost_its_lease_keeps_new_status(
        session: Session, engine: Engine, tmp_path: Path, write_repo: RepoWriter,
        monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_repo(tmp_path / "demo", {"a.py": "x = 1\n"})
    scope = _new_repo(session, root)

    def fail(*_args: Any) -> Any:
        _steal_lease(engine, scope.repo_id)
        raise RepoTooLargeError("quá lớn")

    monkeypatch.setattr(scan_orchestrator, "_analyze_source", fail)
    with pytest.raises(RepoTooLargeError):
        scan_repo(session, scope)
    session.expire_all()
    repo = session.get(Repo, scope.repo_id)
    assert repo is not None and repo.status == SCANNING and repo.error is None


def test_failed_scan_still_marks_failed(session: Session, tmp_path: Path,
                                        write_repo: RepoWriter,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_repo(tmp_path / "demo", {"a.py": "x = 1\n"})
    scope = _new_repo(session, root)

    def fail(*_args: Any) -> Any:
        raise RepoTooLargeError("quá lớn")

    monkeypatch.setattr(scan_orchestrator, "_analyze_source", fail)
    with pytest.raises(RepoTooLargeError):
        scan_repo(session, scope)
    assert scope.repo.status == FAILED and scope.repo.error == "quá lớn"
    assert scope.repo.scanning_started_at is None


# --- Cài GitHub App ---

def test_install_state_is_bound_to_the_admin_who_started(
        app_factory: Factory, gh: tuple[FakeGitHub, FakeApp]) -> None:  # noqa: F811
    oauth, app = gh
    c = app_factory()
    register(c, email="a@acme.vn", company="Acme")
    start = _location(c.get("/api/auth/github/install", params={"step": "authorize"}))
    # Người khác đăng nhập trên cùng trình duyệt (cookie state của người trước vẫn còn).
    register(c, email="b@globex.vn", company="Globex")
    oauth.add("k1", 4242, "b-gh", [("b@globex.vn", True)])
    app.by_user["tok-k1"] = [_user_inst(70, 4242, "b-gh")]
    done = _location(c.get("/api/auth/github/callback",
                           params={"code": "k1", "state": start.params["state"]}))
    assert done.params.get("github_error") == "github_state"
    assert not c.get("/api/github/status").json()["connected"]


# --- Xoá workspace ---

def test_delete_workspace_blocked_while_scanning(app_factory: Factory, no_fallback: None,
                                                 session: Session) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    tenant = session.scalars(select(Tenant).join(Membership).join(User)
                             .where(User.email == "owner@acme.vn")).one()
    tenant_id, name = tenant.id, tenant.name
    session.add(Repo(tenant_id=tenant.id, name="busy", status=SCANNING,
                     scanning_started_at=datetime.now(UTC)))
    session.commit()
    res = c.request("DELETE", "/api/workspace", json={"confirm_name": name})
    assert res.status_code == 409, res.text
    session.expire_all()
    assert session.get(Tenant, tenant_id) is not None

    session.execute(update(Repo).where(Repo.tenant_id == tenant_id)
                    .values(status="ready", scanning_started_at=None))
    session.commit()
    res = c.request("DELETE", "/api/workspace", json={"confirm_name": name})
    assert res.status_code == 204, res.text
    session.expire_all()
    assert session.get(Tenant, tenant_id) is None


# --- MFA, mật khẩu ---

def test_disable_unconfirmed_mfa_reports_not_enabled(
        app_factory: Factory, no_fallback: None, session: Session,
        mfa_key: None) -> None:  # noqa: F811
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    assert c.post("/api/me/mfa/setup", json={"password": PASSWORD}).status_code == 200
    user = session.scalars(select(User).where(User.email == "owner@acme.vn")).one()
    assert mfa.disable(session, user.id) is False
    session.rollback()


def test_password_change_invalidates_reset_links(app_factory: Factory, no_fallback: None,
                                                 session: Session) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    user = session.scalars(select(User).where(User.email == "owner@acme.vn")).one()
    raw = issue_token(session, user, RESET, timedelta(hours=1))
    session.commit()
    res = c.post("/api/me/password", json={"current_password": PASSWORD,
                                           "new_password": PASSWORD + "-moi"})
    assert res.status_code == 204, res.text
    session.expire_all()
    assert consume_token(session, raw, RESET) is None
    assert session.scalar(select(func.count()).select_from(EmailToken).where(
        EmailToken.user_id == user.id, EmailToken.purpose == RESET,
        EmailToken.used_at.is_(None))) == 0


# --- OAuth MCP ---

def test_purge_keeps_client_with_pending_code(app_factory: Factory, no_fallback: None,
                                              session: Session) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn", company="Acme")
    user = session.scalars(select(User).where(User.email == "owner@acme.vn")).one()
    tenant_id = session.scalars(select(Membership.tenant_id)
                                .where(Membership.user_id == user.id)).one()
    at = datetime.now(UTC)
    old = at - timedelta(days=3)
    session.add_all([OAuthClient(client_id="dang-cho", redirect_uris=["https://x"],
                                 created_at=old),
                     OAuthClient(client_id="bo-roi", redirect_uris=["https://x"],
                                 created_at=old)])
    session.flush()
    session.add(OAuthCode(code_hash=b"h" * 32, client_id="dang-cho", user_id=user.id,
                          tenant_id=tenant_id, scope="mcp", redirect_uri="https://x",
                          code_challenge="c" * 43, expires_at=at + timedelta(minutes=5)))
    session.commit()
    oauth_store.purge_stale(session, at)
    session.commit()
    assert session.get(OAuthClient, "dang-cho") is not None
    assert session.get(OAuthClient, "bo-roi") is None


# --- Webhook ---

def test_oversized_webhook_is_rejected_without_500(
        app_factory: Factory, gh: tuple[FakeGitHub, FakeApp]) -> None:  # noqa: F811
    c = app_factory()
    res = c.post("/api/github/webhook", content=b"x" * 1_000_001,
                 headers={"X-GitHub-Event": "installation", "X-Hub-Signature-256": "sha256=0"})
    assert res.status_code == 401
