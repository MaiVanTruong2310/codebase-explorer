"""Nhận diện bài test theo quy ước của pytest và unittest.

Kết quả được tính một lần khi dựng đồ thị (cần biết lớp cha của class) và lưu vào node
(`is_test`). Giới hạn: xem TEST_LIMITATIONS; danh sách này được trả kèm kết quả `tests-for`.

Ý tưởng liên kết test với code qua cạnh gọi lấy từ `graphify_tests_for` của Graphify (xem
docs/reference-graphify.md); quy tắc nhận diện và cài đặt là của dự án này.
"""

from __future__ import annotations

from fnmatch import fnmatchcase

from .parsing.python import FUNCTION, METHOD

TEST_LIMITATIONS = (
    ("Nhận diện theo quy ước mặc định: với pytest là file test_*.py hoặc *_test.py, hàm "
     "test*, class Test*; với unittest là method test* của class kế thừa một lớp có tên kết "
     "thúc bằng TestCase, trong file test*.py. Không đọc pytest.ini, pyproject.toml hay "
     "cấu hình test runner."),
    ("Class unittest được nhận ra qua tên lớp cha (trực tiếp hoặc qua lớp cha trong repo). "
     "Lớp cha ngoài repo có tên không kết thúc bằng TestCase bị bỏ sót."),
    ("Mọi đường dẫn có thư mục tên fixtures bị loại, để không đếm repo mẫu trong "
     "tests/fixtures/."),
    ("Chỉ đi theo cạnh tĩnh (CALLS, MCP_CALLS, DISPATCHES, USES_FIXTURE). Fixture được nối "
     "theo tên tham số; fixture đổi tên bằng name=, fixture autouse, fixture trong class và "
     "fixture của plugin không được nối."),
    "Class test lồng trong class hoặc hàm khác bị bỏ sót.",
    ("Java: bài test là method có annotation @Test, @ParameterizedTest, @RepeatedTest, "
     "@TestFactory hoặc @TestTemplate (JUnit 4/5, TestNG), hoặc annotation tự định nghĩa "
     "trong repo được gắn một trong các annotation đó. Test JUnit 3 (kế thừa TestCase, method "
     "test* không annotation), annotation test định nghĩa ngoài repo và test chạy qua runner "
     "tự viết bị bỏ sót."),
)

UNITTEST_BASE_SUFFIX = "TestCase"
JAVA_TEST_ANNOTATIONS = frozenset({"Test", "ParameterizedTest", "RepeatedTest", "TestFactory",
                                   "TestTemplate"})


def is_java_test(annotations: list[str],
                 test_annotations: frozenset[str] = JAVA_TEST_ANNOTATIONS) -> bool:
    """Method Java là bài test nếu có annotation test (so phần cuối tên: `org.junit.Test`).
    `test_annotations` có thể gồm thêm annotation tự định nghĩa trong repo, xem
    `java_test_annotations`."""
    return any(a.rsplit(".", 1)[-1] in test_annotations for a in annotations)


def java_test_annotations(annotation_types: dict[str, list[str]]) -> frozenset[str]:
    """Annotation test của JUnit cộng annotation tự định nghĩa (composed annotation) được gắn
    một annotation test, kể cả qua nhiều lớp: `@interface MultiLocaleTest` có
    `@ParameterizedTest`. `annotation_types`: tên annotation type -> annotation gắn trên nó."""
    found = set(JAVA_TEST_ANNOTATIONS)
    changed = True
    while changed:
        changed = False
        for name, meta in annotation_types.items():
            if name not in found and any(m.rsplit(".", 1)[-1] in found for m in meta):
                found.add(name)
                changed = True
    return frozenset(found)


def _file_name(path: str) -> str | None:
    """Tên file, hoặc None nếu đường dẫn nằm dưới một thư mục `fixtures`."""
    *dirs, name = path.split("/")
    return None if "fixtures" in dirs else name


def is_test_file(path: str) -> bool:
    """File test theo quy ước pytest mặc định, trừ mọi thứ nằm dưới thư mục `fixtures`."""
    name = _file_name(path)
    return name is not None and (fnmatchcase(name, "test_*.py")
                                 or fnmatchcase(name, "*_test.py"))


def is_unittest_file(path: str) -> bool:
    """File mà unittest tự tìm thấy (mẫu mặc định `test*.py`, gồm cả `tests.py`), hoặc file
    test của pytest (pytest cũng chạy class unittest)."""
    name = _file_name(path)
    return name is not None and (fnmatchcase(name, "test*.py") or is_test_file(path))


def is_test_case(path: str, kind: str, qualname: str | None) -> bool:
    """Bài test kiểu pytest: hàm `test*` cấp module, hoặc method `test*` của class `Test*`
    cấp module, trong file test. Hàm phụ trợ trong file test không phải bài test."""
    if qualname is None or not is_test_file(path):
        return False
    parts = qualname.split(".")
    if kind == FUNCTION:
        return len(parts) == 1 and parts[0].startswith("test")
    if kind == METHOD:
        return len(parts) == 2 and parts[0].startswith("Test") and parts[1].startswith("test")
    return False


def is_unittest_case(path: str, kind: str, qualname: str | None,
                     class_is_test_case: bool) -> bool:
    """Bài test kiểu unittest: method `test*` của class cấp module kế thừa TestCase (tên
    class bất kỳ, ví dụ `BasicTests`), trong file mà unittest hoặc pytest tìm thấy."""
    if qualname is None or kind != METHOD or not class_is_test_case:
        return False
    parts = qualname.split(".")
    return len(parts) == 2 and parts[1].startswith("test") and is_unittest_file(path)
