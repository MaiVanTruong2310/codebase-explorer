"""Giới hạn số lần đăng nhập sai, đếm trong bộ nhớ của tiến trình.

Đủ cho một tiến trình khi chạy cục bộ. Khi chạy nhiều tiến trình hoặc nhiều máy, bộ đếm phải
chuyển sang chỗ dùng chung (DB hoặc Redis); xem docs/design/auth-and-access.md.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class LoginLimiter:
    def __init__(self, max_failures: int, window_seconds: float) -> None:
        self._max = max_failures
        self._window = window_seconds
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, t: float) -> deque[float]:
        q = self._failures.setdefault(key, deque())
        while q and t - q[0] > self._window:
            q.popleft()
        return q

    def blocked(self, *keys: str) -> bool:
        t = time.monotonic()
        with self._lock:
            return any(len(self._recent(k, t)) >= self._max for k in keys)

    def fail(self, *keys: str) -> None:
        t = time.monotonic()
        with self._lock:
            for k in keys:
                self._recent(k, t).append(t)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class SendLimiter:
    """Giới hạn thao tác gửi email (đăng ký, gửi lại thư xác minh, quên mật khẩu, lời mời):
    tối đa `per_target` lần cho mỗi người nhận và `per_ip` lần cho mỗi IP trong `window`
    giây. Chống dùng hệ thống để spam hộp thư người khác và dò token."""

    def __init__(self, per_target: int, per_ip: int, window_seconds: float) -> None:
        self._target = LoginLimiter(per_target, window_seconds)
        self._ip = LoginLimiter(per_ip, window_seconds)

    def allow(self, target: str, ip: str) -> bool:
        """Ghi nhận một lần gửi; False (không ghi) nếu đã vượt hạn mức."""
        if self._target.blocked(target) or self._ip.blocked(ip):
            return False
        self._target.fail(target)
        self._ip.fail(ip)
        return True
