"""Chứng minh công ty sở hữu một domain bằng bản ghi TXT.

Công ty thêm bản ghi `TXT _cbx-verify.<domain> = cbx-verify=<mã>` rồi bấm xác minh; backend hỏi
DNS và so khớp mã. Hỏi qua DNS-over-HTTPS (JSON, `Settings.dns_doh_url`) bằng `httpx` nên không
cần thư viện DNS; chỉ tên domain (thông tin công khai) được gửi tới dịch vụ đó.

Việc tra cứu là một hàm `Resolver` gắn vào `app.state.dns` để test thay bằng bản giả, không gọi
mạng thật. Lỗi mạng hay phản hồi lạ coi như "chưa thấy bản ghi" (không bao giờ coi là đã xác
minh).
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)

# Trả các giá trị TXT của một tên (đã bỏ dấu nháy bao ngoài).
Resolver = Callable[[str], list[str]]

RECORD_PREFIX = "_cbx-verify"
VALUE_PREFIX = "cbx-verify="
_TIMEOUT_SECONDS = 5.0
_TXT_TYPE = 16
# Số lần bấm "Xác minh" tối đa mỗi giờ (api/main.py::dns_limiter), và số domain một công ty
# được thêm (api/routers/admin_access.py::add_domain).
DNS_VERIFY_PER_TENANT_HOUR = 20
DNS_VERIFY_PER_IP_HOUR = 40
MAX_DOMAINS_PER_TENANT = 20


def new_token() -> str:
    return secrets.token_urlsafe(24)


def record_name(domain: str) -> str:
    return f"{RECORD_PREFIX}.{domain}"


def record_value(token: str) -> str:
    return f"{VALUE_PREFIX}{token}"


def is_proven(values: list[str], token: str) -> bool:
    """Có đúng giá trị mong đợi trong các bản ghi TXT không (so khớp chính xác, không chứa)."""
    expected = record_value(token)
    return any(v.strip() == expected for v in values)


def doh_resolver(url: str) -> Resolver:
    """Resolver hỏi một máy chủ DNS-over-HTTPS có API JSON (Cloudflare, Google)."""

    def resolve(name: str) -> list[str]:
        try:
            res = httpx.get(url, params={"name": name, "type": "TXT"},
                            headers={"accept": "application/dns-json"},
                            timeout=_TIMEOUT_SECONDS)
            res.raise_for_status()
            payload = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("tra cứu DNS %s lỗi: %s", name, exc.__class__.__name__)
            return []
        # Phản hồi không phải object JSON (mảng, chuỗi): coi như không có bản ghi.
        answers = payload.get("Answer") if isinstance(payload, dict) else None
        if not isinstance(answers, list):
            return []
        values: list[str] = []
        for answer in answers:
            if isinstance(answer, dict) and answer.get("type") == _TXT_TYPE:
                data = answer.get("data")
                if isinstance(data, str):
                    values.append(data.strip('"'))
        return values

    return resolve
