"""Lớp bảo vệ chung cho API khi triển khai: header của phản hồi và che dữ liệu nhạy cảm trong
log truy cập.

- Mọi phản hồi `/api` có `Cache-Control: no-store`: hồ sơ, danh sách thành viên, đồ thị là
  dữ liệu riêng, không để CDN (Vercel) hay cache trình duyệt giữ lại.
- `X-Content-Type-Options: nosniff`: trình duyệt không đoán lại kiểu nội dung của JSON.
  `X-Frame-Options: DENY` và `Referrer-Policy` cho trường hợp gọi thẳng backend.
- Log truy cập của uvicorn ghi cả query string; URL callback OAuth chứa `code` (đổi lấy
  token) và `state`. Bộ lọc thay giá trị của các tham số đó bằng `***` trước khi ghi.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Tham số trong URL không được ghi ra log (mã OAuth, state, token lời mời nếu có).
SENSITIVE_PARAMS = ("code", "state", "token", "access_token", "id_token")
_SENSITIVE_RE = re.compile(rf"(?<=[?&])({'|'.join(SENSITIVE_PARAMS)})=[^&\s\"]*")
ACCESS_LOGGER = "uvicorn.access"


def redact_query(text: str) -> str:
    """`/cb?code=abc&x=1` -> `/cb?code=***&x=1`."""
    return _SENSITIVE_RE.sub(r"\1=***", text)


class RedactQueryFilter(logging.Filter):
    """Che tham số nhạy cảm trong mọi đối số chuỗi của bản ghi log (uvicorn truyền đường dẫn
    đầy đủ qua `record.args`)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_query(a) if isinstance(a, str) else a
                                for a in record.args)
        elif isinstance(record.msg, str):
            record.msg = redact_query(record.msg)
        return True


APP_LOGGER = "explorer"


def configure_app_logging() -> None:
    """In log INFO của ứng dụng (logger `explorer`) ra màn hình khi chưa ai cấu hình log.

    uvicorn chỉ cấu hình logger của nó, nên không có hàm này thì log INFO của ứng dụng (ví dụ
    thư "gửi" bởi LogMailer khi phát triển) bị bỏ. Nếu logger gốc đã có handler (pytest,
    gunicorn, cấu hình riêng) thì để nguyên, tránh in trùng."""
    logger = logging.getLogger(APP_LOGGER)
    if logger.handlers or logging.getLogger().handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s:     [%(name)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def install_log_redaction() -> None:
    """Gắn bộ lọc vào logger truy cập của uvicorn (gọi nhiều lần không gắn trùng)."""
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(isinstance(f, RedactQueryFilter) for f in logger.filters):
        logger.addFilter(RedactQueryFilter())


_API_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    # Gọi thẳng backend (không qua Vercel) cũng không bị nhúng khung hay lộ URL qua Referer.
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
)


class SecurityHeaders:
    """Header bảo vệ cho mọi phản hồi `/api` (kể cả 401/403 của các lớp chặn bên trong).
    ASGI thuần: `BaseHTTPMiddleware` làm hỏng phản hồi dạng stream (SSE, MCP)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api"):
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                for key, value in _API_HEADERS:
                    name = key.decode()
                    if name not in headers:
                        headers[name] = value.decode()
            await send(message)

        await self.app(scope, receive, send_with_headers)


class OriginCheck:
    """Chống CSRF cho request thay đổi dữ liệu (xem `allowed`). ASGI thuần."""

    def __init__(self, app: ASGIApp, allowed: Callable[[Request], bool]) -> None:
        self.app = app
        self._allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._allowed(Request(scope)):
            response = JSONResponse({"detail": "origin không được phép"}, status_code=403)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
