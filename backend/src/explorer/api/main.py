"""Ứng dụng FastAPI. Chạy: `uvicorn explorer.api.main:app --reload --port 8000`.

Mọi route nằm dưới `/api` (Vite chuyển tiếp `/api` tới backend khi phát triển).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from sqlalchemy.orm import Session, sessionmaker
from starlette.routing import Route

from ..analysis.discover import RepoTooLargeError
from ..assistant.llm import make_llm
from ..auth.dns_verify import DNS_VERIFY_PER_IP_HOUR, DNS_VERIFY_PER_TENANT_HOUR, doh_resolver
from ..auth.mfa import MfaError, MfaUnavailableError
from ..auth.rate_limit import LoginLimiter, SendLimiter
from ..billing.plan_requests import PlanRequestError
from ..billing.pricing import PricingError
from ..connector import oauth_routes
from ..connector.server import MCP_PATH, McpEndpoint, build_server, build_session_manager
from ..core.config import get_settings
from ..core.errors import InvalidQueryError, NotFoundError, PlanLimitError
from ..github.app_auth import InstallationNotLinkedError
from ..github.tarball import GitHubSourceError
from ..mail import make_mailer
from ..ops.maintenance import MaintenanceCache
from ..store.db import make_engine, make_session_factory
from ..worker.scan_orchestrator import ScanInProgressError
from ..worker.upstream import UpstreamCache
from .access_gate import BasicAuthGate
from .client_ip import ClientIpMiddleware
from .hardening import (
    OriginCheck,
    SecurityHeaders,
    configure_app_logging,
    install_log_redaction,
)
from .maintenance_gate import MaintenanceGate
from .routers import (
    admin_access,
    admin_users,
    assistant,
    auth,
    contact,
    github,
    me,
    mfa,
    nodes,
    notifications,
    ops,
    ops_companies,
    repos,
    tenant,
    workspaces,
)

log = logging.getLogger(__name__)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def origin_allowed(request: Request) -> bool:
    """Chống CSRF cho request thay đổi dữ liệu. Trình duyệt luôn gửi `Origin` với POST, PUT,
    PATCH, DELETE từ trang khác; request không phải từ trình duyệt (CLI, test) không có
    `Origin` thì không bị CSRF và được cho qua."""
    if request.method in _SAFE_METHODS:
        return True
    origin = request.headers.get("origin")
    if origin is not None:
        return origin.rstrip("/") in {o.rstrip("/") for o in get_settings().allowed_origins}
    return request.headers.get("sec-fetch-site") != "cross-site"


def create_app(session_factory: sessionmaker[Session] | None = None) -> FastAPI:
    """`session_factory` dùng cho test; mặc định kết nối DATABASE_URL khi khởi động."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # Session manager của MCP connector cần task group sống suốt đời app. Mỗi lần chạy
        # lifespan tạo bản mới (run() chỉ gọi được một lần; test mở nhiều client trên một app).
        manager = build_session_manager(mcp_server)
        app.state.mcp_manager = manager
        async with manager.run():
            if session_factory is not None:
                app.state.session_factory = session_factory
                yield
                return
            engine = make_engine()
            app.state.session_factory = make_session_factory(engine)
            yield
            engine.dispose()

    def sessions() -> sessionmaker[Session]:
        factory: sessionmaker[Session] = app.state.session_factory
        return factory

    def mcp_manager() -> StreamableHTTPSessionManager:
        manager: StreamableHTTPSessionManager = app.state.mcp_manager
        return manager

    mcp_server = build_server(sessions)

    settings = get_settings()
    # Bản triển khai không mở trang tài liệu API (xem Settings.docs_enabled).
    docs = settings.docs_enabled
    app = FastAPI(title="Codebase Explorer", lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url="/redoc" if docs else None,
                  openapi_url="/openapi.json" if docs else None)
    configure_app_logging()
    install_log_redaction()
    app.state.login_limiter = LoginLimiter(settings.login_max_failures,
                                           settings.login_window_minutes * 60)
    app.state.mailer = make_mailer(settings)
    app.state.send_limiter = SendLimiter(settings.email_max_per_target_hour,
                                         settings.email_max_per_ip_hour, 3600)
    app.state.assistant_limiter = SendLimiter(settings.assistant_max_total_per_hour,
                                              settings.assistant_max_per_ip_hour, 3600)
    app.state.assistant_llm = make_llm(settings)
    app.state.upstream = UpstreamCache()
    app.state.dns = doh_resolver(settings.dns_doh_url)  # test thay bằng bản giả
    # Mỗi lần xác minh domain gọi DNS-over-HTTPS (tối đa 5 giây): giới hạn theo workspace và IP.
    app.state.dns_limiter = SendLimiter(DNS_VERIFY_PER_TENANT_HOUR, DNS_VERIFY_PER_IP_HOUR, 3600)
    app.state.oauth_register_limiter = LoginLimiter(settings.mcp_register_max_per_ip_hour, 3600)
    if settings.dev_auth_fallback and not settings.is_local:
        log.error("DEV_AUTH_FALLBACK=true nhưng APP_BASE_URL không phải máy cục bộ: tài khoản "
                  "test bị VÔ HIỆU (mọi request không cookie trả 401). Đặt DEV_AUTH_FALLBACK="
                  "false để bỏ cảnh báo này.")
    elif settings.dev_auth_fallback:
        log.warning("DEV_AUTH_FALLBACK đang bật: request không có cookie chạy dưới tài khoản "
                    "test. Tắt khi triển khai.")

    # Middleware nào thêm sau thì nằm ngoài. Thứ tự từ ngoài vào: ClientIpMiddleware,
    # SecurityHeaders, BasicAuthGate, MaintenanceGate, OriginCheck. Tất cả là ASGI thuần.
    app.add_middleware(OriginCheck, allowed=origin_allowed)

    @app.exception_handler(NotFoundError)
    async def not_found(_request: Request, _exc: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": "không tìm thấy"}, status.HTTP_404_NOT_FOUND)

    @app.exception_handler(InvalidQueryError)
    async def invalid_query(_request: Request, exc: InvalidQueryError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_400_BAD_REQUEST)

    @app.exception_handler(PlanLimitError)
    async def plan_limit(_request: Request, exc: PlanLimitError) -> JSONResponse:
        # `code` giúp giao diện phân biệt lỗi gói với 403 khác và hiện nút nâng cấp.
        return JSONResponse({"detail": str(exc), "code": "plan_limit", "plan": exc.plan},
                            status.HTTP_403_FORBIDDEN)

    @app.exception_handler(PlanRequestError)
    async def plan_request_error(_request: Request, exc: PlanRequestError) -> JSONResponse:
        # 404 dùng chung thông điệp để không lộ yêu cầu của workspace khác.
        detail = "không tìm thấy" if exc.status == status.HTTP_404_NOT_FOUND else str(exc)
        return JSONResponse({"detail": detail, "code": exc.code}, exc.status)

    @app.exception_handler(PricingError)
    async def pricing_error(_request: Request, exc: PricingError) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "code": exc.code}, exc.status)

    @app.exception_handler(MfaError)
    async def mfa_error(_request: Request, exc: MfaError) -> JSONResponse:
        # `code` ổn định (auth/mfa.py) để giao diện hiện thông báo phù hợp.
        code = (status.HTTP_503_SERVICE_UNAVAILABLE if isinstance(exc, MfaUnavailableError)
                else status.HTTP_409_CONFLICT if exc.code == "mfa_already_enabled"
                else status.HTTP_400_BAD_REQUEST)
        return JSONResponse({"detail": str(exc), "code": exc.code}, code)

    @app.exception_handler(ScanInProgressError)
    async def scan_in_progress(_request: Request, exc: ScanInProgressError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(RepoTooLargeError)
    async def too_large(_request: Request, exc: RepoTooLargeError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(InstallationNotLinkedError)
    async def github_not_linked(_request: Request,
                                exc: InstallationNotLinkedError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(GitHubSourceError)
    async def github_source(_request: Request, exc: GitHubSourceError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_400_BAD_REQUEST)

    # Chế độ bảo trì (ops/maintenance.py): 503 cho mọi /api trừ health, trạng thái bảo trì và
    # API Operator.
    app.state.maintenance = MaintenanceCache()
    app.add_middleware(MaintenanceGate)

    # Lớp chặn tạm bằng HTTP Basic cho bản demo công khai; chỉ bật khi đặt BASIC_AUTH_PASSWORD.
    if settings.basic_auth_password:
        app.add_middleware(BasicAuthGate, user=settings.basic_auth_user,
                           password=settings.basic_auth_password)

    # Nằm ngoài các lớp chặn: cả phản hồi 403 (Origin) và 401 (Basic) cũng có no-store.
    app.add_middleware(SecurityHeaders)
    # Ngoài cùng: mọi lớp bên trong (giới hạn theo IP, nhật ký) thấy IP đã xác định.
    app.add_middleware(ClientIpMiddleware, header=settings.client_ip_header,
                       trust_proto=settings.trust_forwarded_proto)

    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    for module in (auth, mfa, me, notifications, workspaces, tenant, admin_users, admin_access,
                   repos, nodes, ops, ops_companies, contact, assistant, github):
        api.include_router(module.router)
    # MCP connector (connector/, docs/design/mcp-server.md): OAuth ở /api/oauth/* và
    # /.well-known/*, MCP server ở đúng đường /api/mcp (không có dấu / cuối, vì đó là URL người
    # dùng nhập vào Claude và phải khớp `resource` trong metadata).
    api.include_router(oauth_routes.router)
    app.include_router(api)
    app.include_router(oauth_routes.well_known)
    app.router.routes.append(Route(MCP_PATH, McpEndpoint(mcp_manager, sessions),
                                   include_in_schema=False))

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    return app


app = create_app()
