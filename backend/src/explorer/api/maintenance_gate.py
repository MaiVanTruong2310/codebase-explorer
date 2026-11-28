"""Chặn request `/api` khi nền tảng đang bảo trì (ops/maintenance.py).

Viết dạng ASGI thuần như `access_gate.BasicAuthGate`, để không làm hỏng phản hồi dạng
stream. Đọc trạng thái qua `app.state.maintenance` (bộ nhớ đệm vài giây); lần đọc DB chạy
trong thread pool để không chặn event loop.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ..ops.maintenance import EXEMPT_PREFIXES, MaintenanceCache

RETRY_AFTER_SECONDS = 60


class MaintenanceGate:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path: str = scope.get("path", "")
        if (scope["type"] != "http" or not path.startswith("/api/")
                or path.startswith(EXEMPT_PREFIXES)):
            await self.app(scope, receive, send)
            return
        state_holder = scope["app"].state
        cache: MaintenanceCache | None = getattr(state_holder, "maintenance", None)
        factory = getattr(state_holder, "session_factory", None)
        if cache is None or factory is None:
            # App chưa có kết nối DB (chưa chạy lifespan): coi như không bảo trì.
            await self.app(scope, receive, send)
            return
        current = await run_in_threadpool(cache.get, factory)
        if not current.enabled:
            await self.app(scope, receive, send)
            return
        body = {"detail": current.message, "code": "maintenance", **current.public()}
        response = JSONResponse(body, status_code=503,
                                headers={"Retry-After": str(RETRY_AFTER_SECONDS)})
        await response(scope, receive, send)
