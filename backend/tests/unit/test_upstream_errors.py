"""check_upstream: lỗi mạng khi hỏi GitHub thành "không biết", không thành 500."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from explorer.github import app_auth
from explorer.store.models import Repo
from explorer.worker import upstream


def _repo() -> Repo:
    return Repo(name="r", source_url="https://github.com/acme/widgets")


def test_network_error_becomes_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_auth, "installation_token_for", lambda repo: None)

    def boom(*_a: Any, **_k: Any) -> str:
        raise httpx.ConnectTimeout("hết giờ https://x/?token=bi-mat")

    monkeypatch.setattr(upstream, "resolve_commit", boom)
    result = upstream.check_upstream(_repo())
    assert result.latest is None and result.source == "github"
    assert result.error is not None and "ConnectTimeout" in result.error
    assert "bi-mat" not in result.error  # không đưa nội dung lỗi (có thể kèm URL/token) ra ngoài


def test_app_error_becomes_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    def gone(repo: Repo) -> str:
        raise app_auth.InstallationGoneError("installation đã bị gỡ")

    monkeypatch.setattr(app_auth, "installation_token_for", gone)
    result = upstream.check_upstream(_repo())
    assert result.latest is None and result.error == "installation đã bị gỡ"


def test_is_scanning_expires_stale_claims() -> None:
    """Lượt quét chiếm quá STALE_AFTER (hoặc không có dấu thời gian) không còn tính là đang quét,
    để người dùng không phải admin cũng khôi phục được repo treo."""
    from datetime import UTC, datetime, timedelta

    from explorer.worker.scan_orchestrator import SCANNING, STALE_AFTER, is_scanning

    now = datetime.now(UTC)
    repo = Repo(name="r", status=SCANNING, scanning_started_at=now - timedelta(minutes=1))
    assert is_scanning(repo, now)
    repo.scanning_started_at = now - STALE_AFTER - timedelta(seconds=1)
    assert not is_scanning(repo, now)
    repo.scanning_started_at = None
    assert not is_scanning(repo, now)
    repo.status, repo.scanning_started_at = "ready", now
    assert not is_scanning(repo, now)
