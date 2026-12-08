"""GET /repos/{id}/commits và GET /repos/{id}/compare: gói, nguồn repo, kết quả và bộ đệm.
GitHub được thay bằng hàm giả; không gọi mạng."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_auth_api import force_plan, register

from explorer.analysis.compare import Comparison
from explorer.api.routers import repos as repos_router
from explorer.github.commits import CommitInfo
from explorer.github.tarball import GitHubRepo
from explorer.store.models import Repo

RepoWriter = Callable[[Path, dict[str, str]], Path]
BASE = "a" * 40
HEAD = "b" * 40


def _make_github(c: TestClient, session: Session, tmp_path: Path, write_repo: RepoWriter) -> str:
    """Repo thật (quét thư mục), rồi đổi nguồn thành URL GitHub giả để gọi endpoint GitHub."""
    root = write_repo(tmp_path / "proj", {"app/core.py": "def f():\n    return 1\n"})
    rid: str = c.post("/api/repos", json={"path": str(root)}).json()["id"]
    session.execute(update(Repo).values(source_url="https://github.com/acme/proj"))
    session.commit()
    return rid


@pytest.fixture()
def fake_github(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(repos_router, "_github_source",
                        lambda _s, _r: (GitHubRepo("acme", "proj"), None))
    monkeypatch.setattr(repos_router, "list_commits", lambda *_a, **_k: [
        CommitInfo(HEAD, "feat: thêm", "An", "2026-12-01T00:00:00Z"),
        CommitInfo(BASE, "fix: sửa", None, None)])

    def fake_compare(_url: str, base: str, head: str, *_a: Any, **_k: Any) -> Comparison:
        calls.append((base, head))
        return Comparison(changed=[], impacted=[], counts={"added": 0}, truncated=False,
                          depth=5, limitations=("giới hạn",))

    monkeypatch.setattr(repos_router, "compare_github", fake_compare)
    return calls


def test_compare_needs_pro_plan(app_factory: Callable[[], TestClient], no_fallback: None,
                                session: Session, tmp_path: Path, write_repo: RepoWriter,
                                fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "starter")
    rid = _make_github(c, session, tmp_path, write_repo)
    res = c.get(f"/api/repos/{rid}/compare", params={"base": BASE, "head": HEAD})
    assert res.status_code == 403, res.text
    assert fake_github == []


def test_compare_and_cache(app_factory: Callable[[], TestClient], no_fallback: None,
                           session: Session, tmp_path: Path, write_repo: RepoWriter,
                           fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "pro")
    rid = _make_github(c, session, tmp_path, write_repo)
    params = {"base": BASE, "head": HEAD.upper()}
    first = c.get(f"/api/repos/{rid}/compare", params=params)
    assert first.status_code == 200, first.text
    assert first.json()["cached"] is False and first.json()["limitations"] == ["giới hạn"]
    second = c.get(f"/api/repos/{rid}/compare", params=params)
    assert second.json()["cached"] is True
    assert fake_github == [(BASE, HEAD)]  # SHA được chuẩn hoá; lần hai không quét lại


def test_compare_rejects_bad_depth(app_factory: Callable[[], TestClient], no_fallback: None,
                                   session: Session, tmp_path: Path, write_repo: RepoWriter,
                                   fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "pro")
    rid = _make_github(c, session, tmp_path, write_repo)
    res = c.get(f"/api/repos/{rid}/compare", params={"base": BASE, "head": HEAD, "depth": 99})
    assert res.status_code == 422


def test_commits_list(app_factory: Callable[[], TestClient], no_fallback: None,
                      session: Session, tmp_path: Path, write_repo: RepoWriter,
                      fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    rid = _make_github(c, session, tmp_path, write_repo)
    res = c.get(f"/api/repos/{rid}/commits")
    assert res.status_code == 200, res.text
    body = res.json()
    assert [x["sha"] for x in body["commits"]] == [HEAD, BASE]
    assert body["commits"][0]["author"] == "An"


def test_local_repo_is_rejected(app_factory: Callable[[], TestClient], no_fallback: None,
                                tmp_path: Path, write_repo: RepoWriter) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "pro")
    root = write_repo(tmp_path / "proj", {"app/core.py": "def f():\n    return 1\n"})
    rid = c.post("/api/repos", json={"path": str(root)}).json()["id"]
    assert c.get(f"/api/repos/{rid}/commits").status_code == 400
    res = c.get(f"/api/repos/{rid}/compare", params={"base": BASE, "head": HEAD})
    assert res.status_code == 400



def test_commits_needs_pro_plan_and_validates_ref(
        app_factory: Callable[[], TestClient], no_fallback: None, session: Session,
        tmp_path: Path, write_repo: RepoWriter, fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "starter")
    rid = _make_github(c, session, tmp_path, write_repo)
    assert c.get(f"/api/repos/{rid}/commits").status_code == 403
    force_plan(c, "pro")
    assert c.get(f"/api/repos/{rid}/commits", params={"ref": "a..b"}).status_code == 400
    assert c.get(f"/api/repos/{rid}/commits").status_code == 200


def test_compare_same_commit_skips_scan_and_bad_ref_is_400(
        app_factory: Callable[[], TestClient], no_fallback: None, session: Session,
        tmp_path: Path, write_repo: RepoWriter, fake_github: list[tuple[str, str]]) -> None:
    c = app_factory()
    register(c, email="owner@acme.vn")
    force_plan(c, "pro")
    rid = _make_github(c, session, tmp_path, write_repo)
    bad = c.get(f"/api/repos/{rid}/compare", params={"base": "x..y", "head": HEAD})
    assert bad.status_code == 400
    same = c.get(f"/api/repos/{rid}/compare", params={"base": HEAD, "head": f" {HEAD} "})
    assert same.status_code == 200, same.text
    assert fake_github == [(HEAD, HEAD)]  # fake thay compare_github; việc bỏ qua quét nằm ở đó
