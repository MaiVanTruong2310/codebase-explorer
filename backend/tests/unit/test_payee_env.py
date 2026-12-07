"""Tài khoản nhận tiền lấy từ biến môi trường (billing/payee.py::from_env), không cần DB."""

from __future__ import annotations

import pytest

from explorer.billing import payee
from explorer.core.config import get_settings


def _env(monkeypatch: pytest.MonkeyPatch, bank_bin: str, account_no: str) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "billing_bank_bin", bank_bin)
    monkeypatch.setattr(s, "billing_account_no", account_no)


def test_from_env_strips_spaces_like_save(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, " 970415 ", "1133 6666 8888")
    to = payee.from_env()
    assert to is not None and to.account_no == "113366668888" and to.source == "env"


def test_from_env_invalid_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    # BIN sai: coi như chưa cấu hình, để không tạo yêu cầu nâng gói không có mã QR.
    _env(monkeypatch, "12", "113366668888")
    assert payee.from_env() is None


def test_from_env_missing_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, "", "")
    assert payee.from_env() is None
