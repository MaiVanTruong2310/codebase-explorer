"""Chuẩn hoá và che IP đăng nhập (auth/login_ips.py)."""

from __future__ import annotations

import pytest

from explorer.auth.login_ips import mask_ip, normalize_ip, present


@pytest.mark.parametrize(("raw", "expected"), [
    ("203.0.113.7", "203.0.113.7"),
    (" 203.0.113.7 ", "203.0.113.7"),
    ("::ffff:198.51.100.23", "198.51.100.23"),  # IPv4 nhúng trong IPv6
    ("2001:DB8:0:0::1", "2001:db8::1"),
    ("fe80::1%eth0", "fe80::1"),  # bỏ zone id
    ("-", None),
    ("testclient", None),
    ("", None),
    (None, None),
])
def test_normalize_ip(raw: str | None, expected: str | None) -> None:
    assert normalize_ip(raw) == expected


def test_mask_keeps_only_the_tail() -> None:
    assert mask_ip("203.0.113.7") == "*.*.*.7"
    assert mask_ip("2001:db8::1a2b") == "*:*:*:*:*:*:*:1a2b"
    assert mask_ip("2001:db8::") == "*:*:*:*:*:*:*:0"
    assert mask_ip(None) is None
    assert mask_ip("không phải ip") is None


def test_present_follows_view() -> None:
    assert present("203.0.113.7", "full") == "203.0.113.7"
    assert present("203.0.113.7", "masked") == "*.*.*.7"
    assert present("203.0.113.7", "hidden") is None
