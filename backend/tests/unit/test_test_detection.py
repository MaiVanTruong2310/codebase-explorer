"""Nhận diện file test và bài test từ một dòng node (không cần DB)."""

import pytest

from explorer.store.queries import is_test_case, is_test_file


@pytest.mark.parametrize(("path", "expected"), [
    ("tests/test_core.py", True),
    ("test_root.py", True),
    ("pkg/core_test.py", True),
    ("src/pkg/tests/test_a.py", True),
    ("tests/conftest.py", False),
    ("tests/helpers.py", False),
    ("app/testing.py", False),
    ("app/latest.py", False),
    ("tests/test_data.json", False),
    # Repo mẫu trong thư mục fixtures không phải test của repo này.
    ("tests/fixtures/python_repos/demo/test_x.py", False),
    ("fixtures/test_x.py", False),
    # `fixtures` chỉ bị loại khi là tên thư mục, không phải tên file.
    ("tests/test_fixtures.py", True),
])
def test_is_test_file(path: str, expected: bool) -> None:
    assert is_test_file(path) is expected


@pytest.mark.parametrize(("path", "kind", "qualname", "expected"), [
    ("tests/test_a.py", "function", "test_one", True),
    ("tests/test_a.py", "function", "testone", True),  # pytest nhận `test*`, không cần `_`
    ("tests/test_a.py", "method", "TestX.test_one", True),
    ("pkg/a_test.py", "function", "test_one", True),
    # Hàm phụ trợ và fixture trong file test không phải bài test.
    ("tests/test_a.py", "function", "_scan", False),
    ("tests/test_a.py", "function", "helper", False),
    # Hàm lồng trong hàm khác.
    ("tests/test_a.py", "function", "test_one.test_inner", False),
    # Method của class không phải Test*.
    ("tests/test_a.py", "method", "Other.test_one", False),
    ("tests/test_a.py", "method", "TestX.helper", False),
    # Class test lồng nhau: giới hạn đã biết, bị bỏ sót.
    ("tests/test_a.py", "method", "TestX.TestInner.test_one", False),
    # Class và file không phải bài test.
    ("tests/test_a.py", "class", "TestX", False),
    ("tests/test_a.py", "file", None, False),
    # Hàm tên test_* ngoài file test là code sản phẩm.
    ("app/core.py", "function", "test_connection", False),
    ("tests/fixtures/demo/test_a.py", "function", "test_one", False),
])
def test_is_test_case(path: str, kind: str, qualname: str | None, expected: bool) -> None:
    assert is_test_case(path, kind, qualname) is expected
