"""Quy tắc theo đường dẫn của truy vấn dead code (không cần DB)."""

from __future__ import annotations

import pytest

from explorer.store.queries.dead_code import is_test_support


@pytest.mark.parametrize("path", [
    "backend/tests/conftest.py",
    "conftest.py",
    "backend/tests/integration/test_auth_api.py",
    "tests/helpers.py",
    "src/test/java/app/FooTest.java",
    "frontend/tests/e2e/cdp-harness.mjs",
    "src/__tests__/util.ts",
    "src/app.spec.ts",
    "pkg/test_util.py",
])
def test_test_support_paths(path: str) -> None:
    assert is_test_support(path)


@pytest.mark.parametrize("path", [
    "backend/src/explorer/auth/email_flow.py",
    "frontend/src/api/client.ts",
    "src/testing_utils.py",  # tên thư mục/file chỉ bắt đầu bằng "test" thì không tính
    "src/main/java/app/Tester.java",
    "spike/week1-treesitter/tsspike/extract.py",
])
def test_product_paths(path: str) -> None:
    assert not is_test_support(path)
