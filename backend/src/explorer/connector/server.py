"""MCP server (SDK `mcp` 2.x, `MCPServer`) gắn vào ứng dụng FastAPI ở đúng đường `/api/mcp`.

- Truyền tải Streamable HTTP, không trạng thái, trả JSON (tool đều là đọc nhanh, không cần SSE
  hay session phía server).
- Xác thực làm ở `McpEndpoint` trước khi tới SDK: thiếu hoặc sai token thì 401 kèm
  `WWW-Authenticate: Bearer resource_metadata=...` (Claude cần đúng dạng này để bắt đầu đăng
  nhập). Người gọi hợp lệ được đặt vào contextvar cho tool đọc. Không dùng phần auth của SDK
  vì quyền gắn với memberships, gói và chính sách của dự án (connector/principal.py).
- Tool đồng bộ (SQLAlchemy) chạy trong thread riêng để không chặn event loop.
- SDK bật chặn DNS rebinding khi host là localhost; ở đây tắt, vì endpoint đã yêu cầu Bearer
  token (trình duyệt không tự gửi được) và đứng sau kiểm tra Origin của app.

Mô tả tool chỉ nói tool làm gì; quy trình dùng nhiều tool để cho skill của plugin
(yêu cầu của directory, docs/design/mcp-server.md mục 5.1).
"""

from __future__ import annotations

import contextvars
from collections.abc import Callable
from typing import Annotated, Any

import anyio.to_thread
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from ..auth.rate_limit import LoginLimiter
from ..core.config import get_settings
from . import tools
from .principal import McpAuthError, McpPrincipal, authenticate

MCP_PATH = "/api/mcp"
PROTECTED_RESOURCE_PATH = "/.well-known/oauth-protected-resource"
MCP_RATE_PER_MINUTE = 120

_principal: contextvars.ContextVar[McpPrincipal | None] = contextvars.ContextVar(
    "mcp_principal", default=None)

SessionFactoryGetter = Callable[[], sessionmaker[Session]]

RepoArg = Annotated[str, Field(description="Id (UUID) hoặc tên repo, lấy từ list_repos.")]
NodeArg = Annotated[str, Field(description="Id node, ví dụ app/core.py::Engine.run; "
                                           "lấy từ search_nodes.")]


def _annotations(title: str) -> ToolAnnotations:
    """Mọi tool ở đây chỉ đọc (directory yêu cầu `title` và `readOnlyHint`)."""
    return ToolAnnotations(title=title, read_only_hint=True, destructive_hint=False,
                           idempotent_hint=True, open_world_hint=False)


def build_server(sessions: SessionFactoryGetter) -> MCPServer[Any]:
    server: MCPServer[Any] = MCPServer(
        name="codebase-explorer", title="Codebase Explorer",
        description="Đồ thị code (hàm, lớp, lời gọi) của các repo trong workspace.")

    async def run(fn: Callable[[Session, McpPrincipal], dict[str, Any]]) -> dict[str, Any]:
        principal = _principal.get()
        if principal is None:  # không qua McpEndpoint: không bao giờ chạy tool
            raise SdkToolError("chưa xác thực")

        def work() -> dict[str, Any]:
            with sessions()() as db:
                return fn(db, principal)

        try:
            return await anyio.to_thread.run_sync(work)
        except tools.ToolError as exc:
            raise SdkToolError(str(exc)) from None

    @server.tool(name="list_repos", title="Liệt kê repo",
                 description="Liệt kê các repo người dùng xem được trong workspace đã kết nối, "
                             "kèm trạng thái quét và commit của đồ thị.",
                 annotations=_annotations("Liệt kê repo"), structured_output=False)
    async def list_repos() -> dict[str, Any]:
        return await run(tools.list_repos_tool)

    @server.tool(name="search_nodes", title="Tìm node",
                 description="Tìm file, lớp, hàm theo tên (không phân biệt hoa thường) trong "
                             "một repo. Trả id node, loại, đường dẫn và số dòng.",
                 annotations=_annotations("Tìm node"), structured_output=False)
    async def search_nodes(repo: RepoArg,
                           query: Annotated[str, Field(description="Chuỗi cần tìm trong tên.")],
                           limit: Annotated[int, Field(ge=1, le=tools.MAX_SEARCH)] = 20,
                           ) -> dict[str, Any]:
        return await run(lambda db, p: tools.search_nodes_tool(db, p, repo, query, limit))

    @server.tool(name="get_node", title="Xem node",
                 description="Thông tin một node (thư mục, file, lớp, hàm) và các node con "
                             "trực tiếp của nó.",
                 annotations=_annotations("Xem node"), structured_output=False)
    async def get_node(repo: RepoArg, node: NodeArg) -> dict[str, Any]:
        return await run(lambda db, p: tools.get_node_tool(db, p, repo, node))

    @server.tool(name="get_neighbors", title="Nơi gọi và được gọi",
                 description="Các hàm, lớp gọi tới node và được node gọi trong `depth` bước, "
                             "theo cạnh gọi, kèm mức tin cậy của từng cạnh và giới hạn của "
                             "cách suy ra.",
                 annotations=_annotations("Nơi gọi và được gọi"), structured_output=False)
    async def get_neighbors(
            repo: RepoArg, node: NodeArg,
            depth: Annotated[int, Field(ge=1, le=10, description="Số bước đi theo cạnh.")] = 1,
            min_confidence: Annotated[str, Field(
                description="Mức tin cậy tối thiểu: high, medium hoặc low.")] = "medium",
    ) -> dict[str, Any]:
        return await run(lambda db, p: tools.get_neighbors_tool(db, p, repo, node, depth,
                                                                min_confidence))

    return server


def build_session_manager(server: MCPServer[Any]) -> StreamableHTTPSessionManager:
    return StreamableHTTPSessionManager(
        app=server._lowlevel_server,  # MCPServer không có API công khai cho phần này
        json_response=True, stateless=True,
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False))


def unauthorized(description: str) -> JSONResponse:
    """401 theo RFC 6750 và RFC 9728, chỉ tới metadata của protected resource.

    Mô tả lỗi (tiếng Việt) chỉ nằm trong thân JSON: header HTTP chỉ nhận ký tự latin-1, và
    `error_description` trong header là tuỳ chọn."""
    settings = get_settings()
    metadata = f"{settings.mcp_issuer}{PROTECTED_RESOURCE_PATH}"
    header = f'Bearer resource_metadata="{metadata}", error="invalid_token"'
    return JSONResponse({"error": "invalid_token", "error_description": description},
                        status_code=401, headers={"WWW-Authenticate": header})


class McpEndpoint:
    """ASGI app cho đúng đường `/api/mcp`: xác thực rồi chuyển cho session manager của SDK."""

    def __init__(self, manager: Callable[[], StreamableHTTPSessionManager],
                 sessions: SessionFactoryGetter) -> None:
        self.manager = manager  # lấy lúc gọi: lifespan tạo session manager mới mỗi lần chạy
        self.sessions = sessions
        # Mỗi tài khoản trong mỗi workspace: tối đa MCP_RATE_PER_MINUTE request mỗi phút. Một
        # số tool (impact, trace) chạy truy vấn đồ thị nặng; không giới hạn thì một token bị lộ
        # hay một agent chạy vòng lặp làm nghẽn DB của mọi người.
        self.limiter = LoginLimiter(MCP_RATE_PER_MINUTE, 60.0)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        if not get_settings().mcp_enabled:
            await JSONResponse({"detail": "không tìm thấy"}, status_code=404)(scope, receive, send)
            return
        request = Request(scope)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            await unauthorized("cần access token")(scope, receive, send)
            return

        def check() -> McpPrincipal:
            with self.sessions()() as db:
                return authenticate(db, token.strip())

        try:
            principal = await anyio.to_thread.run_sync(check)
        except McpAuthError as exc:
            await unauthorized(exc.description)(scope, receive, send)
            return
        ctx = principal.context
        if not self.limiter.hit(f"{ctx.user_id}:{ctx.tenant_id}"):
            await JSONResponse({"detail": "gọi quá nhiều, thử lại sau ít giây"}, status_code=429,
                               headers={"Retry-After": "60"})(scope, receive, send)
            return
        reset = _principal.set(principal)
        try:
            await self.manager().handle_request(scope, receive, send)
        finally:
            _principal.reset(reset)
