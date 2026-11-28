"""API của Operator (chủ nền tảng) và trạng thái bảo trì công khai.

- `GET /maintenance`: công khai, không cần đăng nhập; trang bảo trì đọc để biết khi nào xong.
- `GET|PUT /ops/maintenance`: cần header `X-Ops-Key` khớp `OPS_KEY_SHA256` (ops/keys.py).
  Chưa cấu hình khoá thì trả 404 như không có API này. Sai khoá quá nhiều lần theo IP thì
  429 (dùng chung bộ đếm đăng nhập sai).

Khu Operator ở giao diện hiện chỉ kiểm tra mật khẩu phía trình duyệt, nên không dựa vào nó:
mọi thao tác thay đổi nền tảng phải qua khoá này ở backend.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from ...auth.audit import record
from ...core.config import get_settings
from ...ops.keys import key_matches
from ...ops.maintenance import MAX_MESSAGE, MaintenanceCache, MaintenanceState, write_state
from ..deps import LimiterDep, SessionDep, client_ip

router = APIRouter(tags=["ops"])


class MaintenanceOut(BaseModel):
    enabled: bool
    message: str
    ends_at: datetime | None
    updated_at: datetime | None = None


class MaintenanceIn(BaseModel):
    enabled: bool
    message: str | None = Field(default=None, max_length=MAX_MESSAGE)
    ends_at: datetime | None = None


def _cache(request: Request) -> MaintenanceCache:
    cache: MaintenanceCache = request.app.state.maintenance
    return cache


def _out(state: MaintenanceState, *, with_updated: bool) -> MaintenanceOut:
    return MaintenanceOut(enabled=state.enabled, message=state.message, ends_at=state.ends_at,
                          updated_at=state.updated_at if with_updated else None)


def require_operator(request: Request, limiter: LimiterDep,
                     x_ops_key: Annotated[str | None, Header()] = None) -> None:
    expected = get_settings().ops_key_sha256
    if not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy")
    ip_key = f"ops:{client_ip(request)}"
    if limiter.blocked(ip_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "sai khoá quá nhiều lần")
    if not key_matches(x_ops_key, expected):
        limiter.fail(ip_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "khoá Operator không đúng")


OperatorDep = Annotated[None, Depends(require_operator)]


@router.get("/maintenance")
def public_maintenance(request: Request) -> MaintenanceOut:
    """Trạng thái bảo trì cho mọi người (không lộ thời điểm cập nhật)."""
    state = _cache(request).get(request.app.state.session_factory)
    return _out(state, with_updated=False)


@router.get("/ops/maintenance")
def get_maintenance(request: Request, _op: OperatorDep) -> MaintenanceOut:
    cache = _cache(request)
    cache.invalidate()
    return _out(cache.get(request.app.state.session_factory), with_updated=True)


@router.put("/ops/maintenance")
def set_maintenance(body: MaintenanceIn, request: Request, session: SessionDep,
                    _op: OperatorDep) -> MaintenanceOut:
    """Bật hoặc tắt bảo trì. Có hiệu lực ngay ở tiến trình này, và sau tối đa vài giây ở các
    tiến trình khác (ops/maintenance.py::CACHE_SECONDS). Ghi nhật ký (sự kiện nền tảng,
    không thuộc workspace nào)."""
    state = write_state(session, enabled=body.enabled, message=body.message,
                        ends_at=body.ends_at)
    record(session,
           "platform.maintenance_enabled" if body.enabled else "platform.maintenance_disabled",
           details={"message": state.message,
                    "ends_at": state.ends_at.isoformat() if state.ends_at else None},
           ip=client_ip(request))
    session.commit()
    _cache(request).invalidate()
    return _out(state, with_updated=True)
