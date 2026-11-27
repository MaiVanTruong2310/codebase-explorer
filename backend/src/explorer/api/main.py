"""Ứng dụng FastAPI. Chạy: `uvicorn explorer.api.main:app --reload --port 8000`.

Mọi route nằm dưới `/api` (Vite chuyển tiếp `/api` tới backend khi phát triển).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session, sessionmaker

from ..analysis.discover import RepoTooLargeError
from ..core.errors import InvalidQueryError, NotFoundError, PlanLimitError
from ..store.db import make_engine, make_session_factory
from .routers import me, nodes, repos, tenant


def create_app(session_factory: sessionmaker[Session] | None = None) -> FastAPI:
    """`session_factory` dùng cho test; mặc định kết nối DATABASE_URL khi khởi động."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        if session_factory is not None:
            app.state.session_factory = session_factory
            yield
            return
        engine = make_engine()
        app.state.session_factory = make_session_factory(engine)
        yield
        engine.dispose()

    app = FastAPI(title="Codebase Explorer", lifespan=lifespan)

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

    @app.exception_handler(RepoTooLargeError)
    async def too_large(_request: Request, exc: RepoTooLargeError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    for module in (me, tenant, repos, nodes):
        api.include_router(module.router)
    app.include_router(api)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    return app


app = create_app()
