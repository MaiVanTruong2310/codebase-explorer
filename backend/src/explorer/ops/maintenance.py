"""Chế độ bảo trì của cả nền tảng.

Khi bật, mọi request `/api` (trừ `EXEMPT_PREFIXES`) nhận 503 với `code = "maintenance"`, và
giao diện chuyển người dùng sang trang bảo trì. Dùng trước khi triển khai thay đổi lớn
(migration, đổi pipeline), để không ai ghi dữ liệu giữa chừng.

Trạng thái lưu ở bảng `platform_settings` (dòng `maintenance`), nên còn nguyên khi khởi động
lại hay triển khai bản mới, và mọi tiến trình đều thấy. Mỗi tiến trình giữ bản đọc trong
`CACHE_SECONDS` giây để không truy vấn DB ở mọi request; tiến trình vừa đổi trạng thái xoá
bản đọc của nó ngay, tiến trình khác thấy sau tối đa `CACHE_SECONDS` giây.

Không đọc được DB thì coi như không bảo trì (mở): DB hỏng đã có lỗi riêng, không nên báo
nhầm thành "đang bảo trì".
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from ..store.models import PlatformSetting

log = logging.getLogger(__name__)

KEY = "maintenance"
CACHE_SECONDS = 5.0
MAX_MESSAGE = 500
DEFAULT_MESSAGE = "Hệ thống đang được bảo trì để nâng cấp. Vui lòng quay lại sau ít phút."

# Vẫn chạy khi bảo trì: kiểm tra sức khoẻ, xem trạng thái bảo trì, và API của Operator (để
# tắt bảo trì).
EXEMPT_PREFIXES = ("/api/health", "/api/maintenance", "/api/ops/")


@dataclass(frozen=True, slots=True)
class MaintenanceState:
    enabled: bool = False
    message: str = DEFAULT_MESSAGE
    # Thời điểm dự kiến xong, chỉ để hiển thị; không tự tắt bảo trì.
    ends_at: datetime | None = None
    updated_at: datetime | None = None

    def public(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "message": self.message,
                "ends_at": self.ends_at.isoformat() if self.ends_at else None}


OFF = MaintenanceState()


def read_state(db: Session) -> MaintenanceState:
    row = db.get(PlatformSetting, KEY)
    if row is None:
        return OFF
    value = row.value or {}
    ends_raw = value.get("ends_at")
    ends_at = datetime.fromisoformat(ends_raw) if isinstance(ends_raw, str) else None
    message = value.get("message")
    return MaintenanceState(enabled=bool(value.get("enabled")),
                            message=message if isinstance(message, str) and message
                            else DEFAULT_MESSAGE,
                            ends_at=ends_at, updated_at=row.updated_at)


def write_state(db: Session, *, enabled: bool, message: str | None,
                ends_at: datetime | None) -> MaintenanceState:
    """Ghi trạng thái mới (không commit)."""
    clean = (message or "").strip()[:MAX_MESSAGE] or DEFAULT_MESSAGE
    value = {"enabled": enabled, "message": clean,
             "ends_at": ends_at.isoformat() if ends_at else None}
    row = db.get(PlatformSetting, KEY)
    if row is None:
        row = PlatformSetting(key=KEY, value=value)
        db.add(row)
    else:
        row.value = value
    row.updated_at = datetime.now(UTC)
    db.flush()
    return MaintenanceState(enabled=enabled, message=clean, ends_at=ends_at,
                            updated_at=row.updated_at)


class MaintenanceCache:
    """Bản đọc trạng thái bảo trì trong bộ nhớ của tiến trình, hết hạn sau `ttl` giây."""

    def __init__(self, ttl: float = CACHE_SECONDS) -> None:
        self._ttl = ttl
        self._lock = threading.Lock()
        self._value: MaintenanceState | None = None
        self._expires = 0.0

    def get(self, factory: sessionmaker[Session]) -> MaintenanceState:
        now = time.monotonic()
        with self._lock:
            if self._value is not None and now < self._expires:
                return self._value
        try:
            with factory() as db:
                value = read_state(db)
        except SQLAlchemyError:
            log.exception("không đọc được trạng thái bảo trì; coi như không bảo trì")
            value = OFF
        with self._lock:
            self._value, self._expires = value, now + self._ttl
        return value

    def invalidate(self) -> None:
        with self._lock:
            self._value, self._expires = None, 0.0
