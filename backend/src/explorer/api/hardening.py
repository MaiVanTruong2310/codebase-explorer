"""Lớp bảo vệ chung cho API khi triển khai: header của phản hồi và che dữ liệu nhạy cảm trong
log truy cập.

- Mọi phản hồi `/api` có `Cache-Control: no-store`: hồ sơ, danh sách thành viên, đồ thị là
  dữ liệu riêng, không để CDN (Vercel) hay cache trình duyệt giữ lại.
- `X-Content-Type-Options: nosniff`: trình duyệt không đoán lại kiểu nội dung của JSON.
- Log truy cập của uvicorn ghi cả query string; URL callback OAuth chứa `code` (đổi lấy
  token) và `state`. Bộ lọc thay giá trị của các tham số đó bằng `***` trước khi ghi.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable

from fastapi import Request, Response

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


async def no_store_headers(request: Request,
                           call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response
