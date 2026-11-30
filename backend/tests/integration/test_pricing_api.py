"""Bảng giá lưu ở server: công khai đọc giá, Operator phát hành, và số tiền nâng gói dùng
giá đã phát hành (billing/pricing.py, api/routers/ops.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_auth_api import register

from explorer.core.config import get_settings
from explorer.core.plans import PAID_PLAN_PRICES_VND
from explorer.ops.keys import hash_key

KEY = "khoa-operator-dung-cho-test-1234567890"
OPS = {"X-Ops-Key": KEY}

NEW_PRICES = {"pro": {"monthly": 500_000, "annual": 450_000},
              "teams": {"monthly": 800_000, "annual": 700_000}}


@pytest.fixture()
def billing(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "ops_key_sha256", hash_key(KEY))
    monkeypatch.setattr(s, "billing_bank_bin", "970415")
    monkeypatch.setattr(s, "billing_account_no", "113366668888")
    monkeypatch.setattr(s, "billing_account_name", "CONG TY TEST")
    monkeypatch.setattr(s, "billing_bank_name", "VietinBank")


def test_public_pricing_defaults_to_plans_constant(
        app_factory: Callable[[], TestClient], billing: None) -> None:
    c = app_factory()
    body = c.get("/api/pricing").json()
    assert body["version"] == 1
    assert body["prices"]["pro"]["monthly"] == PAID_PLAN_PRICES_VND["pro"]["monthly"]
    assert body["prices"]["teams"]["annual"] == PAID_PLAN_PRICES_VND["teams"]["annual"]


def test_publish_requires_operator_key(app_factory: Callable[[], TestClient],
                                       billing: None) -> None:
    c = app_factory()
    assert c.get("/api/ops/pricing").status_code == 401
    assert c.post("/api/ops/pricing", json={"prices": NEW_PRICES, "note": "thử"}).status_code == 401


def test_publish_then_public_and_history_reflect_it(
        app_factory: Callable[[], TestClient], billing: None) -> None:
    c = app_factory()
    res = c.post("/api/ops/pricing", headers=OPS,
                 json={"prices": NEW_PRICES, "note": "tăng giá theo hạ tầng"})
    assert res.status_code == 200, res.text
    assert res.json()["version"] == 2 and res.json()["prices"]["pro"]["monthly"] == 500_000
    # Trang công khai thấy ngay (còn nguyên sau khi tạo client mới: lưu ở DB, không ở trình duyệt).
    assert app_factory().get("/api/pricing").json()["version"] == 2
    history = c.get("/api/ops/pricing", headers=OPS).json()["versions"]
    assert [v["version"] for v in history] == [2, 1]  # mới nhất trước


@pytest.mark.parametrize("prices,note,code", [
    ({"pro": {"monthly": 300_000, "annual": 400_000},
      "teams": NEW_PRICES["teams"]}, "năm cao hơn tháng", 400),  # annual > monthly
    ({"pro": {"monthly": 5_000, "annual": 5_000},
      "teams": NEW_PRICES["teams"]}, "dưới mức tối thiểu", 400),  # < MIN_PRICE
])
def test_publish_business_validation(app_factory: Callable[[], TestClient], billing: None,
                                     prices: dict[str, Any], note: str, code: int) -> None:
    c = app_factory()
    res = c.post("/api/ops/pricing", headers=OPS, json={"prices": prices, "note": note})
    assert res.status_code == code and res.json()["code"] == "invalid_prices"
    # Phát hành lỗi không tạo phiên bản mới.
    assert c.get("/api/pricing").json()["version"] == 1


def test_short_note_rejected(app_factory: Callable[[], TestClient], billing: None) -> None:
    c = app_factory()
    assert c.post("/api/ops/pricing", headers=OPS,
                  json={"prices": NEW_PRICES, "note": "a"}).status_code == 422


def test_plan_request_amount_uses_published_price(
        app_factory: Callable[[], TestClient], no_fallback: None, billing: None) -> None:
    operator = app_factory()
    assert operator.post("/api/ops/pricing", headers=OPS,
                         json={"prices": NEW_PRICES, "note": "giá mới"}).status_code == 200
    owner = app_factory()
    register(owner, email="owner@acme.vn", plan="starter")
    req = owner.post("/api/tenant/plan-requests", json={"plan": "pro", "cycle": "monthly"}).json()
    # Dùng giá vừa phát hành (500_000), không phải giá mặc định 390_000.
    assert req["amount_vnd"] == 500_000
    teams = owner.post("/api/tenant/plan-requests", json={"plan": "teams", "seats": 3})
    # Yêu cầu Pro đang chờ nên tạo Teams bị chặn; huỷ rồi thử lại.
    assert teams.status_code == 409
    owner.post(f"/api/tenant/plan-requests/{req['id']}/cancel")
    teams2 = owner.post("/api/tenant/plan-requests", json={"plan": "teams", "seats": 3}).json()
    assert teams2["amount_vnd"] == 800_000 * 3  # giá teams mới × 3 seat
