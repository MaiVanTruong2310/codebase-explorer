"""Thông báo của người dùng hiện tại (chuông ở thanh trên console).

Mọi truy vấn lọc theo tài khoản đang đăng nhập; thông báo của người khác trả 404 như thông
báo không tồn tại. Thông báo được sinh ở `notifications/service.py`, không có API tạo.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response, status

from ...core.errors import NotFoundError
from ...notifications import service
from ..auth_schemas import NotificationOut, NotificationPage, UnreadCountOut
from ..deps import AccountDep, SessionDep

router = APIRouter(prefix="/me/notifications", tags=["notifications"])

LimitParam = Query(default=20, ge=1, le=service.MAX_PAGE)
BeforeParam = Query(default=None)
UnreadOnlyParam = Query(default=False)


def _out(row: service.NotificationRow) -> NotificationOut:
    n = row.note
    return NotificationOut(id=n.id, kind=n.kind, created_at=n.created_at, read_at=n.read_at,
                           tenant_id=n.tenant_id, tenant_name=row.tenant_name,
                           params=dict(n.params or {}))


@router.get("")
def list_notifications(session: SessionDep, account: AccountDep, limit: int = LimitParam,
                       before: uuid.UUID | None = BeforeParam,
                       unread_only: bool = UnreadOnlyParam) -> NotificationPage:
    """Thông báo mới nhất trước, của mọi workspace và của tài khoản. Phân trang bằng
    `before` (id lấy từ `next_before`)."""
    user_id = account.user.id
    rows = service.list_for(session, user_id, limit=limit, before=before,
                            unread_only=unread_only)
    items = [_out(r) for r in rows]
    return NotificationPage(items=items,
                            next_before=items[-1].id if len(items) == limit else None,
                            unread_count=service.unread_count(session, user_id))


@router.get("/unread-count")
def unread_count(session: SessionDep, account: AccountDep) -> UnreadCountOut:
    """Số thông báo chưa đọc; nhẹ, để frontend hỏi định kỳ."""
    return UnreadCountOut(unread_count=service.unread_count(session, account.user.id))


@router.post("/read-all")
def read_all(session: SessionDep, account: AccountDep) -> UnreadCountOut:
    service.mark_all_read(session, account.user.id)
    session.commit()
    return UnreadCountOut(unread_count=0)


@router.post("/{note_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def read_one(note_id: uuid.UUID, session: SessionDep, account: AccountDep) -> Response:
    if not service.mark_read(session, account.user.id, note_id):
        raise NotFoundError("notification")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(note_id: uuid.UUID, session: SessionDep, account: AccountDep) -> Response:
    if not service.delete_one(session, account.user.id, note_id):
        raise NotFoundError("notification")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
