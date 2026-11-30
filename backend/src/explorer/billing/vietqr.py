"""Tạo mã VietQR chuyển khoản nhanh 24/7 (NAPAS 247) ngay trong backend.

Lý do tự tạo: trang https://vietqr.vn/qr-create chỉ là form nhập tay và không công khai API.
API `POST https://api.vietqr.io/v2/generate` cần client id và API key, và theo thông báo của
vietqr.io sẽ ngừng chạy từ 01/01/2027. Link ảnh nhanh `img.vietqr.io` thì không cần khoá,
nhưng mỗi lần mở trang lại gửi số tài khoản và số tiền tới dịch vụ ngoài. VietQR là chuẩn
công khai của NAPAS dựa trên EMVCo Merchant-Presented QR, nên chỉ cần tự ghép chuỗi
rồi vẽ ảnh QR bằng `segno` (thư viện repo đã dùng cho MFA). Cách này không gọi mạng và
không cần bí mật.

Cấu trúc chuỗi (mỗi trường là ID 2 chữ số + độ dài 2 chữ số + giá trị):

- `00` phiên bản dữ liệu "01"; `01` "12" (QR động, dùng một lần vì có số tiền).
- `38` thông tin người nhận: `00` GUID NAPAS "A000000727"; `01` gồm `00` BIN ngân hàng
  (6 số) và `01` số tài khoản; `02` mã dịch vụ "QRIBFTTA" (chuyển tới tài khoản).
- `53` tiền tệ "704" (VND); `54` số tiền; `58` quốc gia "VN".
- `62` dữ liệu thêm: `08` nội dung chuyển khoản.
- `63` CRC-16/CCITT-FALSE của toàn bộ chuỗi trước đó, kể cả "6304".

Giới hạn: nội dung chuyển khoản chỉ dùng chữ không dấu và số, vì nhiều ngân hàng bỏ ký tự đặc
biệt. Tên chủ tài khoản không nằm trong chuỗi QR; ứng dụng ngân hàng tự tra theo số tài khoản.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import segno

NAPAS_GUID = "A000000727"
SERVICE_TO_ACCOUNT = "QRIBFTTA"
CURRENCY_VND = "704"
COUNTRY_VN = "VN"

MAX_AMOUNT_DIGITS = 13
MAX_MEMO = 50

_BIN = re.compile(r"\d{6}")
_ACCOUNT = re.compile(r"[0-9A-Za-z]{6,19}")
_MEMO = re.compile(r"[0-9A-Za-z ]+")


class VietQRError(ValueError):
    """Thông tin chuyển khoản không hợp lệ (BIN, số tài khoản, số tiền, nội dung)."""


@dataclass(frozen=True, slots=True)
class Transfer:
    bank_bin: str
    account_no: str
    amount_vnd: int
    memo: str


def _tlv(tag: str, value: str) -> str:
    if len(value) > 99:
        raise VietQRError(f"trường {tag} dài quá 99 ký tự")
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE: đa thức 0x1021, giá trị đầu 0xFFFF, không đảo bit."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def validate(transfer: Transfer) -> None:
    if not _BIN.fullmatch(transfer.bank_bin):
        raise VietQRError("BIN ngân hàng phải gồm đúng 6 chữ số")
    if not _ACCOUNT.fullmatch(transfer.account_no):
        raise VietQRError("số tài khoản phải gồm 6–19 chữ hoặc số")
    if transfer.amount_vnd <= 0 or len(str(transfer.amount_vnd)) > MAX_AMOUNT_DIGITS:
        raise VietQRError("số tiền phải dương và tối đa 13 chữ số")
    if len(transfer.memo) > MAX_MEMO or not _MEMO.fullmatch(transfer.memo):
        raise VietQRError("nội dung chỉ gồm chữ không dấu, số, khoảng trắng; tối đa 50 ký tự")


def payload(transfer: Transfer) -> str:
    """Chuỗi VietQR để mã hoá vào ảnh QR."""
    validate(transfer)
    beneficiary = _tlv("00", transfer.bank_bin) + _tlv("01", transfer.account_no)
    merchant = (_tlv("00", NAPAS_GUID) + _tlv("01", beneficiary)
                + _tlv("02", SERVICE_TO_ACCOUNT))
    body = (_tlv("00", "01") + _tlv("01", "12") + _tlv("38", merchant)
            + _tlv("53", CURRENCY_VND) + _tlv("54", str(transfer.amount_vnd))
            + _tlv("58", COUNTRY_VN) + _tlv("62", _tlv("08", transfer.memo)) + "6304")
    return body + f"{crc16_ccitt(body.encode('ascii')):04X}"


def svg_data_uri(data: str) -> str:
    """Ảnh QR dạng `data:image/svg+xml`, nền trắng để quét được cả khi giao diện tối."""
    # make_qr: luôn là QR thường; ứng dụng ngân hàng không đọc Micro QR.
    return str(segno.make_qr(data, error="m").svg_data_uri(scale=5, border=4, dark="#000",
                                                           light="#fff"))
