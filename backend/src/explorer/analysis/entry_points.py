"""Decorator (Python) hoặc annotation (Java) có thể đăng ký hàm cho framework gọi.

Lời gọi từ framework không có trong đồ thị tĩnh, nên hàm có "điểm vào" như vậy mà 0 nơi gọi
không có nghĩa là không dùng. Chỉ là gợi ý: không biết annotation tự viết làm gì.
"""

from __future__ import annotations

from .parsing.python import entry_decorator as python_entry_decorator
from .test_detection import attribute_name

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


# Decorator TS/JS làm framework gọi method hoặc class (NestJS, Angular, TypeORM...). Khác Java,
# đây là danh sách cho phép: decorator lạ (`@ApiProperty`, `@IsString`, `@UseGuards`) thường
# chỉ gắn thông tin, nên không coi là điểm vào. So theo phần cuối tên (`Nest.Get` -> `Get`).
_TS_ENTRY_DECORATORS = frozenset({
    # NestJS: HTTP, GraphQL, microservice, websocket, lịch, sự kiện, hàng đợi
    "Controller", "Get", "Post", "Put", "Patch", "Delete", "Options", "Head", "All", "Sse",
    "Resolver", "Query", "Mutation", "Subscription", "ResolveField", "ResolveProperty",
    "MessagePattern", "EventPattern", "GrpcMethod", "GrpcStreamMethod", "SubscribeMessage",
    "WebSocketGateway", "Cron", "Interval", "Timeout", "OnEvent", "Process", "Processor",
    "Catch", "Injectable", "Module", "Command", "SubCommand",
    # Angular
    "Component", "Directive", "Pipe", "NgModule", "HostListener",
    # TypeORM, MikroORM: hook vòng đời entity
    "BeforeInsert", "AfterInsert", "BeforeUpdate", "AfterUpdate", "BeforeRemove",
    "AfterRemove", "AfterLoad", "BeforeCreate", "AfterCreate",
})
NEXT_ENTRY_PREFIX = "next:"  # decorator giả, xem `languages/typescript.py::next_entries`
# Decorator giả `package:export` cho hàm, class mà entry của một package trong repo export ra
# (API của thư viện, giai đoạn 3 T12), xem `languages/typescript.py::package_entries`.
PACKAGE_ENTRY = "package:export"


def ts_entry_decorator(decorators: list[str]) -> str | None:
    """Decorator đầu tiên làm framework gọi hàm (`Get`, `Cron`...), hoặc decorator giả
    `next:<loại>` của quy ước file Next.js, `package:export` của API thư viện; None nếu không
    có."""
    for name in decorators:
        if name.startswith(NEXT_ENTRY_PREFIX) or name == PACKAGE_ENTRY or (
                name.rsplit(".", 1)[-1] in _TS_ENTRY_DECORATORS):
            return name
    return None


# Điểm vào giả cho hàm `upgrade`/`downgrade` của một file migration Alembic: Alembic nạp
# module theo tên file rồi gọi hai hàm này bằng tên, không có lời gọi tĩnh nào trong repo.
ALEMBIC_MIGRATION = "alembic:migration"
_ALEMBIC_NAMES = frozenset({"upgrade", "downgrade"})
# Thư mục script của Alembic, mặc định là `<script_location>/versions`; hai bố cục phổ biến.
_ALEMBIC_DIRS = ("/migrations/versions/", "/alembic/versions/")


def is_alembic_migration(path: str, name: str) -> bool:
    """Hàm `upgrade`/`downgrade` nằm trong thư mục `migrations/versions` hoặc `alembic/versions`.
    Chỉ dựa trên tên hàm và đường dẫn vì biến `down_revision` của module không có trong đồ thị."""
    if name not in _ALEMBIC_NAMES:
        return False
    p = "/" + path.replace("\\", "/")
    return any(seg in p for seg in _ALEMBIC_DIRS)


# Attribute C# làm framework gọi method hoặc class (ASP.NET Core, Azure Functions, SignalR,
# NUnit/MSTest setup, BenchmarkDotNet). Danh sách cho phép như TS: attribute lạ thường chỉ gắn
# thông tin. So theo phần cuối tên, bỏ hậu tố `Attribute`.
_CSHARP_ENTRY_ATTRIBUTES = frozenset({
    "ApiController", "Route", "HttpGet", "HttpPost", "HttpPut", "HttpDelete", "HttpPatch",
    "HttpHead", "HttpOptions", "AcceptVerbs", "Function", "FunctionName", "HubMethodName",
    "ModuleInitializer", "SetUp", "OneTimeSetUp", "TearDown", "OneTimeTearDown",
    "TestInitialize", "TestCleanup", "ClassInitialize", "ClassCleanup", "AssemblyInitialize",
    "AssemblyCleanup", "GlobalSetup", "Benchmark",
})
# Attribute giả `languages/csharp.py` gắn cho method runtime gọi theo tên: `static Main` và
# `<Main>$` của top-level statements (không gắn cho property hay instance method tên `Main`).
CSHARP_MAIN = "csharp:main"


def csharp_entry_attribute(attributes: list[str], name: str | None = None) -> str | None:
    """Attribute đầu tiên làm framework gọi method, hoặc `csharp:main` cho điểm vào chương
    trình."""
    del name  # điểm vào theo tên đã được glue đánh dấu bằng attribute giả
    for attr in attributes:
        if attr == CSHARP_MAIN or attribute_name(attr) in _CSHARP_ENTRY_ATTRIBUTES:
            return attr
    return None


# Decorator giả `languages/go.py` gắn cho hàm được runtime, thư viện chuẩn hoặc người dùng ngoài
# repo gọi: `go:main`, `go:init`, `go:exported`, `go:interface`, `go:abstract`.
GO_ENTRY_PREFIX = "go:"


def go_entry_decorator(decorators: list[str]) -> str | None:
    for name in decorators:
        if name.startswith(GO_ENTRY_PREFIX):
            return name
    return None


def entry_decorator_for(path: str, decorators: list[str], name: str | None = None) -> str | None:
    """Điểm vào theo ngôn ngữ của file chứa node. `name` (tên hàm) để nhận ra hàm được framework
    gọi theo tên mà không có decorator, ví dụ `upgrade`/`downgrade` của Alembic."""
    if path.endswith(".java"):
        return java_entry_annotation(decorators)
    if path.endswith(".go"):
        return go_entry_decorator(decorators)
    if path.endswith(".cs"):
        return csharp_entry_attribute(decorators, name)
    if path.endswith(_TS_JS_EXTENSIONS):
        return ts_entry_decorator(decorators)
    if name is not None and is_alembic_migration(path, name):
        return ALEMBIC_MIGRATION
    return python_entry_decorator(decorators)
