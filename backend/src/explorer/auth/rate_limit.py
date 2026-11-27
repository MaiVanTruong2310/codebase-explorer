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
