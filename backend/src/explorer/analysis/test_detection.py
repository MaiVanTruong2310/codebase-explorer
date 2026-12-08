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
    ("TypeScript/JavaScript: mỗi lời gọi it/test (kèm .only, .skip, .each...) trong file "
     "*.test.*, *.spec.*, *-spec.*, *_test.*, *.cy.* hoặc dưới thư mục __tests__, e2e, cypress "
     "là một bài test ảo, đặt tên theo tiêu đề describe và it. Không đọc cấu hình Jest, Vitest "
     "hay Playwright. Tiêu đề không phải chuỗi cố định được đặt tên test@<thứ tự>, nên ID đổi "
     "khi chèn bài test mới. Lời gọi trong beforeEach/afterEach... được nối vào bài test qua "
     "cạnh USES_FIXTURE; test.step không tách thành node riêng."),
    ("C#: bài test là method có attribute [Fact], [Theory] (xUnit), [Test], [TestCase], "
     "[TestCaseSource] (NUnit), [TestMethod], [DataTestMethod] (MSTest). Constructor của "
     "class test và method [SetUp], [OneTimeSetUp], [TestInitialize], [ClassInitialize] được "
     "nối vào bài test qua cạnh USES_FIXTURE. Attribute test tự định nghĩa (kế thừa "
     "FactAttribute) và IClassFixture<T> chưa được nhận ra."),
    ("Go: bài test là hàm TestXxx, BenchmarkXxx, FuzzXxx, ExampleXxx trong file *_test.go, và "
     "method TestXxx của struct nhúng suite.Suite (testify). Mỗi bài test được nối tới "
     "TestMain cùng thư mục, bài test testify tới SetupSuite/SetupTest/BeforeTest/"
     "SetupSubTest, qua cạnh USES_FIXTURE. Test con t.Run không thành node riêng; suite của "
     "thư viện test khác testify chưa được nhận ra."),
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


CSHARP_TEST_ATTRIBUTES = frozenset({"Fact", "Theory", "Test", "TestCase", "TestCaseSource",
                                    "TestMethod", "DataTestMethod"})
CSHARP_SETUP_ATTRIBUTES = frozenset({"SetUp", "OneTimeSetUp", "TestInitialize",
                                     "ClassInitialize"})


def attribute_name(name: str) -> str:
    """`Xunit.FactAttribute` -> `Fact`: bỏ namespace và hậu tố `Attribute`."""
    short = name.rsplit(".", 1)[-1]
    if short.endswith("Attribute") and short != "Attribute":
        return short[:-len("Attribute")]
    return short


def is_csharp_test(attributes: list[str]) -> bool:
    return any(attribute_name(a) in CSHARP_TEST_ATTRIBUTES for a in attributes)


def is_csharp_setup(attributes: list[str]) -> bool:
    return any(attribute_name(a) in CSHARP_SETUP_ATTRIBUTES for a in attributes)


_TS_TEST_SUFFIXES = (".test", ".spec", "-spec", "_test", ".cy")
_TS_TEST_DIRS = frozenset({"__tests__", "e2e", "cypress"})
_TS_EXTENSIONS = frozenset({"ts", "tsx", "mts", "cts", "js", "jsx", "mjs", "cjs"})


def is_ts_test_file(path: str) -> bool:
    """File test TS/JS theo quy ước thường gặp của Jest, Vitest, Mocha, Playwright, Cypress:
    `*.test.ts`, `*.spec.tsx`, `app.e2e-spec.ts`, `*_test.js`, `*.cy.ts`, hoặc file dưới thư
    mục `__tests__/`, `e2e/`, `cypress/`. Trừ mọi thứ dưới thư mục `fixtures`."""
    *dirs, name = path.split("/")
    if "fixtures" in dirs:
        return False
    stem, _, ext = name.rpartition(".")
    if not stem or ext not in _TS_EXTENSIONS:
        return False
    return stem.endswith(_TS_TEST_SUFFIXES) or any(d in _TS_TEST_DIRS for d in dirs)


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
