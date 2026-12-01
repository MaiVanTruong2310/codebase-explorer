"""Số liệu tổng hợp cho Operator, đọc từ DB (ops/overview.py, api/routers/ops.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_auth_api import register

from explorer.core.config import get_settings
from explorer.ops.keys import hash_key

KEY = "khoa-operator-dung-cho-test-1234567890"
OPS = {"X-Ops-Key": KEY}


@pytest.fixture()
def ops_key(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "ops_key_sha256", hash_key(KEY))
    monkeypatch.setattr(s, "billing_bank_bin", "970415")
    monkeypatch.setattr(s, "billing_account_no", "113366668888")
    monkeypatch.setattr(s, "billing_account_name", "CONG TY TEST")
    monkeypatch.setattr(s, "billing_bank_name", "VietinBank")


def _overview(operator: TestClient) -> list[dict[str, Any]]:
    res = operator.get("/api/ops/overview", headers=OPS)
    assert res.status_code == 200, res.text
    out: list[dict[str, Any]] = res.json()
    return out


def test_requires_operator(app_factory: Callable[[], TestClient], no_fallback: None,
                           ops_key: None) -> None:
    assert app_factory().get("/api/ops/overview").status_code == 401


def test_lists_real_workspaces_without_personal_data(
        app_factory: Callable[[], TestClient], no_fallback: None, ops_key: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    rows = _overview(app_factory())
    assert len(rows) == 1
    row = rows[0]
    assert row["name"] == "Acme Việt Nam" and row["plan"] == "starter"
    assert row["members"] == 1 and row["active_members"] == 1 and row["admins"] == 1
    assert row["mfa_members"] == 0 and row["mrr"] == 0 and row["cycle"] is None
    assert "owner@acme.vn" not in str(rows)  # không lộ email


def test_mrr_comes_from_the_approved_request(
        app_factory: Callable[[], TestClient], no_fallback: None, ops_key: None) -> None:
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    operator = app_factory()
    req = owner.post("/api/tenant/plan-requests", json={"plan": "pro", "cycle": "annual"})
    assert req.status_code == 201, req.text
    # Yêu cầu đang chờ chưa tính doanh thu.
    assert _overview(operator)[0]["mrr"] == 0
    done = operator.post(f"/api/ops/plan-requests/{req.json()['id']}/approve", headers=OPS,
                         json={})
    assert done.status_code == 200, done.text
    row = _overview(operator)[0]
    assert row["plan"] == "pro" and row["cycle"] == "annual" and row["mrr"] == 312_000
