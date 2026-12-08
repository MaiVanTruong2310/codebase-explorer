"""Đọc thân request có giới hạn kích thước."""

from __future__ import annotations

from starlette.requests import Request


class BodyTooLargeError(Exception):
    """Thân request vượt giới hạn."""


async def read_limited(request: Request, limit: int) -> bytes:
    """Thân request, đọc theo từng đoạn và dừng ngay khi vượt `limit` byte: không gom cả thân
    vào RAM trước khi kiểm (`request.body()` thì có). Content-Length khai lớn hơn `limit` bị
    từ chối trước khi đọc. Vượt giới hạn thì ném `BodyTooLargeError`."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise BodyTooLargeError
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise BodyTooLargeError
    return bytes(data)
