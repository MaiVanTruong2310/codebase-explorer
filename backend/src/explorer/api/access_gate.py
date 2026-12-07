"""Chặn truy cập tạm thời bằng HTTP Basic khi triển khai công khai mà chưa có auth.

Không thay cho auth thật (tài khoản, phiên, quyền theo repo): mọi người biết mật khẩu
chung đều dùng chung tài khoản test. Gỡ khi auth backend được merge.

Viết dạng ASGI thuần (không dùng `BaseHTTPMiddleware`) để không làm hỏng phản hồi dạng
stream như SSE sau này. Bỏ qua `/api/health` để load balancer kiểm tra sức khoẻ được.
"""

from __future__ import annotations

import base64
import binascii
import hmac

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

# Webhook GitHub tự kiểm chữ ký HMAC (github/webhook_verify.py), GitHub không gửi được Basic.
# MCP connector (connector/): Claude gửi `Authorization: Bearer` và gọi OAuth từ máy chủ của
# Anthropic, nên không qua được Basic. Các đường này tự xác thực bằng token và phiên web.
EXEMPT_PATHS = frozenset({"/api/health", "/api/github/webhook", "/api/mcp"})
# Có dấu / cuối, để `/api/mcpxyz` không lọt qua.
EXEMPT_PREFIXES = ("/api/mcp/", "/api/oauth/", "/.well-known/")
REALM = 'Basic realm="codebase-explorer", charset="UTF-8"'


class BasicAuthGate:
    def __init__(self, app: ASGIApp, user: str, password: str,
                 exempt: frozenset[str] = EXEMPT_PATHS) -> None:
        if not password:
            raise ValueError("cần mật khẩu cho BasicAuthGate")
        self.app = app
        self._expected = f"{user}:{password}".encode()
        self._exempt = exempt

    def _allowed(self, header: bytes | None) -> bool:
        if header is None:
            return False
        scheme, _, value = header.partition(b" ")
        if scheme.lower() != b"basic":
            return False
        try:
            given = base64.b64decode(value.strip(), validate=True)
        except (binascii.Error, ValueError):
            return False
        return hmac.compare_digest(given, self._expected)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] != "http" or scope["path"] in self._exempt
                or scope["path"].startswith(EXEMPT_PREFIXES)):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        if self._allowed(headers.get(b"authorization")):
            await self.app(scope, receive, send)
            return
        response = JSONResponse({"detail": "cần đăng nhập"}, status_code=401,
                                headers={"WWW-Authenticate": REALM})
        await response(scope, receive, send)
