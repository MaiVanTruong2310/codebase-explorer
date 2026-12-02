"""Thay đổi giữa hai lần quét (worker/scan_changes.py, GET /scan-changes) và phát hiện bản
mới (worker/upstream.py, GET /updates), cùng quy tắc quét lại của developer."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_auth_api import invite_and_accept, register

from explorer.store.models import Repo
from explorer.worker.upstream import Upstream

RepoWriter = Callable[[Path, dict[str, str]], Path]

V1 = {
    "app/core.py": "def keep():\n    return 1\n\n\ndef edit():\n    return 1\n\n\n"
                   "def gone():\n    return 1\n",
    "app/util.py": "def helper():\n    return 0\n",
}
V2 = {
    "app/core.py": "\n\ndef keep():\n    return 1\n\n\ndef edit():\n    return 2\n\n\n"
                   "def fresh():\n    return 1\n",
    "app/util.py": "def helper():\n    return 0\n",
    "app/new_mod.py": "class Box:\n    def open(self):\n        return True\n",
}


def _changes(c: TestClient, rid: str, **params: Any) -> dict[str, Any]:
    res = c.get(f"/api/repos/{rid}/scan-changes", params=params)
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def _by_change(body: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"added": [], "modified": [], "removed": []}
    for item in body["items"]:
        out[item["change"]].append(item["node_id"])
    return {k: sorted(v) for k, v in out.items()}


def test_rescan_records_added_modified_removed(app_factory: Callable[[], TestClient],
                                               no_fallback: None, tmp_path: Path,
                                               write_repo: RepoWriter) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")
    root = write_repo(tmp_path / "proj", V1)
    repo = admin.post("/api/repos", json={"path": str(root)}).json()
    rid = repo["id"]
    # Lần quét đầu: chưa có gì để so.
    assert repo["changes_summary"]["baseline"] is True
    first = _changes(admin, rid)
    assert first["items"] == [] and first["limitations"] == []

    (root / "app" / "core.py").write_text(V2["app/core.py"], encoding="utf-8")
    write_repo(root, {"app/new_mod.py": V2["app/new_mod.py"]})
    rescanned = admin.post(f"/api/repos/{rid}/scan")
    assert rescanned.status_code == 200, rescanned.text
    summary = rescanned.json()["changes_summary"]
    assert summary["baseline"] is False and summary["modified_known"] is True

    found = _by_change(_changes(admin, rid))
    assert found["added"] == ["app/core.py::fresh", "app/new_mod.py",
                              "app/new_mod.py::Box", "app/new_mod.py::Box.open"]
    # keep chỉ bị đẩy xuống 2 dòng: không tính là sửa. util.py không đổi.
    assert found["modified"] == ["app/core.py", "app/core.py::edit"]
    assert found["removed"] == ["app/core.py::gone"]
    assert summary["counts"] == {"added": 4, "modified": 2, "removed": 1}

    only_removed = _changes(admin, rid, change="removed")
    assert [i["node_id"] for i in only_removed["items"]] == ["app/core.py::gone"]
    assert only_removed["total"] == 1
    assert admin.get(f"/api/repos/{rid}/scan-changes",
                     params={"change": "renamed"}).status_code == 400
    assert any("Đổi tên" in x for x in _changes(admin, rid)["limitations"])

    # Workspace khác không thấy repo này (404 như repo không tồn tại).
    other = app_factory()
    register(other, email="owner@beta.vn", company="Beta")
    assert other.get(f"/api/repos/{rid}/scan-changes").status_code == 404
    assert other.get(f"/api/repos/{rid}/updates").status_code == 404

    # Quét lại khi không đổi gì: không còn thay đổi nào.
    again = admin.post(f"/api/repos/{rid}/scan").json()["changes_summary"]
    assert again["counts"] == {"added": 0, "modified": 0, "removed": 0}
    assert _changes(admin, rid)["items"] == []


def _fake_upstream(c: TestClient, latest: str | None) -> None:
    def checker(_repo: Repo) -> Upstream:
        return Upstream("local", latest, datetime.now(UTC))

    cache = c.app.state.upstream  # type: ignore[attr-defined]
    cache.checker = checker
    cache._items.clear()


def test_updates_and_developer_rescan_rule(app_factory: Callable[[], TestClient],
                                           no_fallback: None, tmp_path: Path,
                                           write_repo: RepoWriter) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")
    dev = app_factory()
    invite_and_accept(admin, dev, "dev@acme.vn", role="developer")
    root = write_repo(tmp_path / "proj", V1)
    rid = admin.post("/api/repos", json={"path": str(root)}).json()["id"]

    # Thư mục không phải repo git: không biết có bản mới; developer theo khoảng chờ.
    _fake_upstream(admin, None)
    up = admin.get(f"/api/repos/{rid}/updates").json()
    assert up["has_update"] is None and up["latest_commit"] is None
    assert dev.post(f"/api/repos/{rid}/scan").status_code == 429

    # Nguồn có commit "a", đồ thị chưa gắn commit nào (thư mục test không phải repo git).
    _fake_upstream(admin, "a" * 40)
    up = dev.get(f"/api/repos/{rid}/updates").json()
    assert up["has_update"] is True and up["current_commit"] is None
    # Có bản mới thì developer quét được ngay, không phải chờ.
    res = dev.post(f"/api/repos/{rid}/scan")
    assert res.status_code == 200, res.text


def test_no_update_blocks_developer(app_factory: Callable[[], TestClient], no_fallback: None,
                                    tmp_path: Path, write_repo: RepoWriter,
                                    session: Session) -> None:
    admin = app_factory()
    register(admin, email="owner@acme.vn")
    dev = app_factory()
    invite_and_accept(admin, dev, "dev@acme.vn", role="developer")
    root = write_repo(tmp_path / "proj", V1)
    rid = admin.post("/api/repos", json={"path": str(root)}).json()["id"]
    # Thư mục test không phải repo git: đặt commit của đồ thị và của nguồn giả cùng là "b",
    # tức là đồ thị đã dựng từ commit mới nhất.
    row = session.get(Repo, uuid.UUID(rid))
    assert row is not None
    row.commit_sha = "b" * 40
    session.commit()
    _fake_upstream(admin, "b" * 40)
    up = dev.get(f"/api/repos/{rid}/updates").json()
    assert up["has_update"] is False
    res = dev.post(f"/api/repos/{rid}/scan")
    assert res.status_code == 409 and "chưa có bản mới" in res.json()["detail"]
    # Owner/admin vẫn quét được.
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 200


def test_scan_claim_is_atomic_and_expires(app_factory: Callable[[], TestClient],
                                          no_fallback: None, tmp_path: Path,
                                          write_repo: RepoWriter, session: Session) -> None:
    """Repo đang được quét (lượt chiếm còn mới) thì lượt khác bị 409 và không đụng vào trạng
    thái; lượt chiếm quá hạn (tiến trình chết) thì quét lại được."""
    from datetime import timedelta

    from explorer.worker.scan_orchestrator import SCANNING, STALE_AFTER

    admin = app_factory()
    register(admin, email="owner@acme.vn")
    root = write_repo(tmp_path / "proj", V1)
    rid = admin.post("/api/repos", json={"path": str(root)}).json()["id"]

    repo = session.get(Repo, uuid.UUID(rid))
    assert repo is not None
    started = datetime.now(UTC)
    repo.status, repo.scanning_started_at = SCANNING, started
    session.commit()
    res = admin.post(f"/api/repos/{rid}/scan")
    assert res.status_code == 409, res.text
    session.expire_all()
    assert repo.status == SCANNING and repo.scanning_started_at == started  # lượt kia còn nguyên

    repo.scanning_started_at = started - STALE_AFTER - timedelta(minutes=1)
    session.commit()
    assert admin.post(f"/api/repos/{rid}/scan").status_code == 200
    session.expire_all()
    assert repo.status == "ready" and repo.scanning_started_at is None
