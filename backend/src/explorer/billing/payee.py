"""Tài khoản nhận tiền khi nâng gói (in trên mã VietQR, billing/vietqr.py).

Thứ tự đọc:

1. Dòng `billing_payee` trong bảng `platform_settings`, do Operator nhập ở `/ops/billing`.
   Lưu ở DB nên đổi ngay, không cần sửa biến môi trường hay triển khai lại.
2. Nếu chưa có dòng đó: biến môi trường `BILLING_BANK_BIN`, `BILLING_ACCOUNT_NO`,
   `BILLING_ACCOUNT_NAME`, `BILLING_BANK_NAME` (core/config.py).
3. Nếu cả hai đều thiếu BIN hoặc số tài khoản: chưa cấu hình. Khi đó không tạo được yêu cầu
   nâng gói và không có mã QR.

Số tài khoản không phải bí mật (nó được in trên mã QR cho người chuyển), nhưng nhật ký chỉ
ghi 4 số cuối. Giá trị được kiểm tra bằng `vietqr.validate` khi lưu, nên dòng trong DB luôn
tạo được mã QR. Biến môi trường thì chỉ được kiểm tra khi tạo mã.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import PlatformSetting
from . import vietqr

KEY = "billing_payee"
MAX_NAME = 100

PayeeSource = Literal["settings", "env"]


class PayeeError(ValueError):
    """Thông tin tài khoản nhận tiền không hợp lệ."""


@dataclass(frozen=True, slots=True)
class Payee:
    bank_bin: str
    bank_name: str
    account_no: str
    account_name: str
    source: PayeeSource
    updated_at: datetime | None = None

    @property
    def masked_account(self) -> str:
        return "*" * max(len(self.account_no) - 4, 0) + self.account_no[-4:]


def _clean_name(value: str | None) -> str:
    return " ".join((value or "").split())[:MAX_NAME]


def from_settings(db: Session) -> Payee | None:
    row = db.get(PlatformSetting, KEY)
    if row is None:
        return None
    value = row.value or {}
    bank_bin, account_no = str(value.get("bank_bin") or ""), str(value.get("account_no") or "")
    if not bank_bin or not account_no:
        return None
    return Payee(bank_bin=bank_bin, account_no=account_no,
                 bank_name=str(value.get("bank_name") or ""),
                 account_name=str(value.get("account_name") or ""),
                 source="settings", updated_at=row.updated_at)


def from_env() -> Payee | None:
    s = get_settings()
    bank_bin, account_no = s.billing_bank_bin.strip(), s.billing_account_no.strip()
    if not bank_bin or not account_no:
        return None
    return Payee(bank_bin=bank_bin, account_no=account_no,
                 bank_name=_clean_name(s.billing_bank_name),
                 account_name=_clean_name(s.billing_account_name), source="env")


def current(db: Session) -> Payee | None:
    """Tài khoản đang dùng; None nếu chưa cấu hình ở cả DB lẫn biến môi trường."""
    return from_settings(db) or from_env()


def save(db: Session, *, bank_bin: str, account_no: str, bank_name: str | None,
         account_name: str | None) -> Payee:
    """Kiểm tra rồi ghi vào `platform_settings` (không commit). Sai thì ném PayeeError."""
    bank_bin, account_no = bank_bin.strip(), account_no.strip().replace(" ", "")
    try:
        # Số tiền và nội dung mẫu chỉ để kiểm tra BIN và số tài khoản tạo được mã QR.
        vietqr.validate(vietqr.Transfer(bank_bin=bank_bin, account_no=account_no,
                                        amount_vnd=1, memo="CEX"))
    except vietqr.VietQRError as exc:
        raise PayeeError(str(exc)) from exc
    value = {"bank_bin": bank_bin, "account_no": account_no,
             "bank_name": _clean_name(bank_name), "account_name": _clean_name(account_name)}
    row = db.get(PlatformSetting, KEY)
    if row is None:
        row = PlatformSetting(key=KEY, value=value)
        db.add(row)
    else:
        row.value = value
    row.updated_at = datetime.now(UTC)
    db.flush()
    return Payee(bank_bin=bank_bin, account_no=account_no, bank_name=value["bank_name"],
                 account_name=value["account_name"], source="settings",
                 updated_at=row.updated_at)


def clear(db: Session) -> bool:
    """Xoá cấu hình trong DB (quay về biến môi trường); trả False nếu không có gì để xoá."""
    row = db.get(PlatformSetting, KEY)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True
