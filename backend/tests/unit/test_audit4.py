"""Đợt rà soát thứ tư, phần không cần DB: package.json lồng sâu, dấu phẩy thừa trong chuỗi
JSONC, đường dẫn code có NUL/gạch ngược, chữ ký webhook ngoài ASCII, trần bộ đệm upstream,
quy ước điểm vào của dead_code, file test trong architecture, đọc body có giới hạn."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from explorer.analysis.discover.code_reader import safe_rel_path
from explorer.analysis.kinds import FUNCTION, METHOD
from explorer.analysis.resolve.ts_modules import (
    _condition_target,
    _export_entry,
    parse_jsonc,
    strip_jsonc,
)
from explorer.api.body import BodyTooLargeError, read_limited
from explorer.core.errors import NotFoundError
from explorer.github.webhook_verify import signature, verify_signature
from explorer.store.models import Repo
from explorer.store.queries.architecture import _is_test_support as arch_test_support
from explorer.store.queries.dead_code import _by_convention, is_test_support
from explorer.store.queries.rows import NodeInfo
from explorer.worker.upstream import Upstream, UpstreamCache

# --- package.json / JSONC ---

def test_deeply_nested_exports_do_not_crash() -> None:
    nested: Any = "./a.js"
    for _ in range(500):
        nested = [nested]
    # Trước khi sửa: nhánh mảng không giới hạn độ sâu nên RecursionError làm sập lần quét.
    assert _condition_target(nested) is None
    assert _export_entry(nested, ".") is None
    assert _condition_target([["./a.js"]]) == "./a.js"


def test_parse_jsonc_rejects_absurd_nesting() -> None:
    data = b'{"exports": ' + b"[" * 50_000 + b"]" * 50_000 + b"}"
    assert parse_jsonc(data) is None


def test_strip_jsonc_keeps_commas_inside_strings() -> None:
    text = '{"a": "x,}", "b": "y, ]", "c": [1, 2, /* c */ ], // z\n}'
    assert parse_jsonc(text.encode()) == {"a": "x,}", "b": "y, ]", "c": [1, 2]}
    assert strip_jsonc('{"k": "//không phải chú thích"}') == '{"k": "//không phải chú thích"}'


# --- Đọc code ---

@pytest.mark.parametrize("path", ["a\x00b.py", "a\\..\\..\\secret", "..\\x", "../x", "/etc/x"])
def test_safe_rel_path_rejects(path: str) -> None:
    with pytest.raises(NotFoundError):
        safe_rel_path(path)


def test_safe_rel_path_accepts_normal() -> None:
    assert str(safe_rel_path("src/app/main.py")) == "src/app/main.py"


# --- Webhook ---

def test_webhook_signature_non_ascii_header_is_rejected() -> None:
    body = b"{}"
    assert verify_signature(b"s", body, signature(b"s", body))
    assert not verify_signature(b"s", body, "sha256=chữ-ký")  # trước đây: TypeError, 500


# --- Bộ đệm upstream ---

def test_upstream_cache_is_bounded() -> None:
    cache = UpstreamCache(checker=lambda repo: Upstream("local", None, datetime.now(UTC)), ttl=60,
                          max_items=10)
    for _ in range(100):
        cache.get(cast(Repo, SimpleNamespace(id=uuid.uuid4())))
    assert len(cache._items) <= 10


# --- dead_code / architecture ---

def _info(name: str, path: str, kind: str = METHOD) -> NodeInfo:
    return NodeInfo(f"{path}::{name}", kind, name, path, None, name, 1, 2, False, None, [],
                    None, False)


@pytest.mark.parametrize(("name", "path"), [
    ("constructor", "src/user.service.ts"),
    ("constructor", "lib/a.js"),
    ("~Order", "Shop/Order.cs"),
    ("operator +", "Shop/Money.cs"),
    ("implicit operator decimal", "Shop/Money.cs"),
    ("main", "app.py"),
])
def test_conventional_entry_points(name: str, path: str) -> None:
    assert _by_convention(_info(name, path))


def test_ordinary_methods_are_not_entry_points() -> None:
    assert not _by_convention(_info("constructor", "app.py", FUNCTION))
    assert not _by_convention(_info("operator_add", "Shop/Money.cs"))
    assert not _by_convention(_info("run", "src/a.ts"))


@pytest.mark.parametrize("path", [
    "src/user.test.ts", "src/__tests__/a.ts", "tests/helpers.py", "Shop.Tests/OrderTests.cs",
    "Shop.UnitTests/Fakes.cs", "src/test/java/a/ATest.java", "conftest.py",
])
def test_architecture_skips_test_support(path: str) -> None:
    assert arch_test_support(path)


@pytest.mark.parametrize("path", ["src/user.ts", "Shop/Order.cs", "app/tests.py",
                                  "src/main/java/a/A.java"])
def test_architecture_keeps_product_code(path: str) -> None:
    assert not arch_test_support(path)
    assert not is_test_support(path)


# --- Đọc body có giới hạn ---

async def _echo(request: Request) -> Response:
    try:
        body = await read_limited(request, 10)
    except BodyTooLargeError:
        return JSONResponse({"too_large": True}, status_code=413)
    return JSONResponse({"len": len(body)})


def test_read_limited() -> None:
    c = TestClient(Starlette(routes=[Route("/x", _echo, methods=["POST"])]))
    assert c.post("/x", content=b"12345").json() == {"len": 5}
    assert c.post("/x", content=b"x" * 11).status_code == 413

    def chunks() -> Any:
        yield b"x" * 6
        yield b"x" * 6

    # Không có Content-Length (chunked): vẫn dừng khi vượt giới hạn.
    assert c.post("/x", content=chunks()).status_code == 413
