"""Decorator (Python) hoặc annotation (Java) có thể đăng ký hàm cho framework gọi.

Lời gọi từ framework không có trong đồ thị tĩnh, nên hàm có "điểm vào" như vậy mà 0 nơi gọi
không có nghĩa là không dùng. Chỉ là gợi ý: không biết annotation tự viết làm gì.
"""

from __future__ import annotations

from .parsing.python import entry_decorator as python_entry_decorator

_TS_JS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")

# Annotation Java chỉ đánh dấu hoặc bọc method, không làm framework gọi nó. So theo phần cuối
# của tên (`org.junit.Test` -> `Test`).
_JAVA_MARKERS = frozenset({
    # java.lang và kiểm tra null, validation
    "Override", "Deprecated", "SuppressWarnings", "SafeVarargs", "FunctionalInterface",
    "Nullable", "NonNull", "Nonnull", "NotNull", "CheckForNull", "Valid", "Validated",
    # bọc hành vi của lời gọi thường
    "Transactional", "Cacheable", "CacheEvict", "CachePut", "Retryable", "Async",
    "PreAuthorize", "PostAuthorize", "Secured", "RolesAllowed", "Timed", "Counted",
    "Synchronized", "SneakyThrows", "Generated", "JsonIgnore", "JsonProperty", "JsonCreator",
    # bài test được nhận diện riêng (is_test), không tính là điểm vào
    "Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate", "DisplayName",
    "Tag", "Disabled", "Ignore", "Timeout", "ValueSource", "CsvSource", "MethodSource",
    "EnumSource", "NullSource", "EmptySource", "ArgumentsSource", "CsvFileSource",
})


def java_entry_annotation(annotations: list[str]) -> str | None:
    """Annotation đầu tiên có thể làm framework gọi method (`GetMapping`, `Scheduled`,
    `EventListener`, `Bean`, `BeforeEach`...), None nếu chỉ có annotation đánh dấu."""
    for name in annotations:
        if name.rsplit(".", 1)[-1] not in _JAVA_MARKERS:
            return name
    return None


def entry_decorator_for(path: str, decorators: list[str]) -> str | None:
    """Điểm vào theo ngôn ngữ của file chứa node."""
    if path.endswith(".java"):
        return java_entry_annotation(decorators)
    if path.endswith(_TS_JS_EXTENSIONS):
        # Decorator NestJS/Angular và quy ước Next.js là giai đoạn 2 của plan TS/JS; chưa
        # báo điểm vào để không áp quy tắc decorator của Python lên TS/JS.
        return None
    return python_entry_decorator(decorators)
