"""Mã VietQR (billing/vietqr.py) và giá nâng gói (core/plans.py)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from explorer.billing import vietqr
from explorer.billing.plan_requests import REFERENCE_LEN, REFERENCE_PREFIX, new_reference
from explorer.core.plans import PAID_PLAN_PRICES_VND, plan_rank, upgrade_amount_vnd

TRANSFER = vietqr.Transfer(bank_bin="970415", account_no="113366668888", amount_vnd=390_000,
                           memo="CEXABCD2345")


def _fields(data: str) -> dict[str, str]:
    """Tách chuỗi TLV một cấp: ID 2 số, độ dài 2 số, giá trị."""
    out: dict[str, str] = {}
    i = 0
    while i < len(data):
        tag, size = data[i:i + 2], int(data[i + 2:i + 4])
        out[tag] = data[i + 4:i + 4 + size]
        i += 4 + size
    return out


def test_crc_matches_standard_check_value() -> None:
    # Giá trị kiểm tra chuẩn của CRC-16/CCITT-FALSE với chuỗi "123456789".
    assert vietqr.crc16_ccitt(b"123456789") == 0x29B1


def test_payload_fields() -> None:
    data = vietqr.payload(TRANSFER)
    top = _fields(data)
    assert top["00"] == "01" and top["01"] == "12"
    assert top["53"] == "704" and top["54"] == "390000" and top["58"] == "VN"
    merchant = _fields(top["38"])
    assert merchant["00"] == "A000000727" and merchant["02"] == "QRIBFTTA"
    assert _fields(merchant["01"]) == {"00": "970415", "01": "113366668888"}
    assert _fields(top["62"]) == {"08": "CEXABCD2345"}
    # CRC là 4 ký tự cuối, tính trên mọi thứ trước nó kể cả "6304".
    assert data[-8:-4] == "6304"
    assert int(data[-4:], 16) == vietqr.crc16_ccitt(data[:-4].encode())


@pytest.mark.parametrize("change", [
    {"bank_bin": "97041"},
    {"account_no": "12-34-56"},
    {"amount_vnd": 0},
    {"amount_vnd": 10 ** 13},
    {"memo": "Nâng gói"},
    {"memo": "X" * 51},
])
def test_invalid_transfer_rejected(change: dict[str, object]) -> None:
    fields = {"bank_bin": TRANSFER.bank_bin, "account_no": TRANSFER.account_no,
              "amount_vnd": TRANSFER.amount_vnd, "memo": TRANSFER.memo, **change}
    with pytest.raises(vietqr.VietQRError):
        vietqr.payload(vietqr.Transfer(**fields))  # type: ignore[arg-type]


def test_svg_is_data_uri() -> None:
    assert vietqr.svg_data_uri(vietqr.payload(TRANSFER)).startswith("data:image/svg+xml")


def test_reference_format() -> None:
    ref = new_reference()
    assert ref.startswith(REFERENCE_PREFIX) and len(ref) == len(REFERENCE_PREFIX) + REFERENCE_LEN
    assert not set(ref[len(REFERENCE_PREFIX):]) & set("01OIL")


def test_upgrade_amounts() -> None:
    assert upgrade_amount_vnd("pro", "monthly", 1) == 390_000
    assert upgrade_amount_vnd("pro", "annual", 1) == 312_000 * 12
    assert upgrade_amount_vnd("teams", "monthly", 3) == 690_000 * 3
    with pytest.raises(ValueError):
        upgrade_amount_vnd("enterprise", "monthly", 1)
    assert plan_rank("starter") < plan_rank("pro") < plan_rank("teams")
    assert plan_rank("gold") == plan_rank("starter")


def test_prices_match_pricing_page() -> None:
    """Giá tính tiền phải khớp giá trên trang Bảng giá."""
    ts = (Path(__file__).resolve().parents[3] / "frontend" / "src" / "features" / "pricing"
          / "pricingData.ts").read_text(encoding="utf-8")
    for plan, prices in PAID_PLAN_PRICES_VND.items():
        block = ts.split(f'id: "{plan}"', 1)[1].split("features:", 1)[0]
        monthly = re.search(r"monthlyPriceVnd: ([\d_]+)", block)
        annual = re.search(r"annualPriceVnd: ([\d_]+)", block)
        assert monthly and annual
        assert int(monthly.group(1).replace("_", "")) == prices["monthly"]
        assert int(annual.group(1).replace("_", "")) == prices["annual"]
