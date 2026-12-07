"""Giới hạn số lần thao tác theo khoá (email, IP...), đếm trong bộ nhớ của tiến trình.

Đủ cho một tiến trình khi chạy cục bộ. Khi chạy nhiều tiến trình hoặc nhiều máy, bộ đếm phải
chuyển sang chỗ dùng chung (DB hoặc Redis); xem docs/design/auth-and-access.md.

Bộ nhớ có trần: kiểm tra một khoá không tạo khoá mới, khoá hết lượt trong cửa sổ bị xoá, và
số khoá tối đa là `max_keys` (vượt thì dọn khoá cũ, rồi bỏ bớt khoá ít dùng nhất). Không có
trần thì gửi request với email/IP ngẫu nhiên làm phình bộ nhớ tới khi tiến trình chết.
"""

from __future__ import annotations

import threading
import time
from collections import deque

DEFAULT_MAX_KEYS = 50_000


class LoginLimiter:
    def __init__(self, max_failures: int, window_seconds: float,
                 max_keys: int = DEFAULT_MAX_KEYS) -> None:
        self._max = max_failures
        self._window = window_seconds
        self._max_keys = max_keys
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _count(self, key: str, t: float) -> int:
        """Số lần trong cửa sổ; xoá khoá khi đã hết lượt. Gọi khi đang giữ khoá."""
        q = self._failures.get(key)
        if q is None:
            return 0
        while q and t - q[0] > self._window:
            q.popleft()
        if not q:
            del self._failures[key]
            return 0
        return len(q)

    def _add(self, key: str, t: float) -> None:
        q = self._failures.get(key)
        if q is None:
            if len(self._failures) >= self._max_keys:
                self._shrink(t)
            q = self._failures[key] = deque()
        q.append(t)

    def _shrink(self, t: float) -> None:
        """Dọn khoá đã hết lượt; còn đầy thì bỏ khoá có lần gần nhất cũ nhất (tối đa 1/10)."""
        for key in list(self._failures):
            self._count(key, t)
        if len(self._failures) < self._max_keys:
            return
        oldest = sorted(self._failures, key=lambda k: self._failures[k][-1])
        for key in oldest[: max(1, self._max_keys // 10)]:
            del self._failures[key]

    def blocked(self, *keys: str) -> bool:
        t = time.monotonic()
        with self._lock:
            return any(self._count(k, t) >= self._max for k in keys)

    def fail(self, *keys: str) -> None:
        t = time.monotonic()
        with self._lock:
            for k in keys:
                self._count(k, t)
                self._add(k, t)

    def hit(self, *keys: str) -> bool:
        """Kiểm và ghi trong cùng một lần giữ khoá: True và ghi một lần cho mọi khoá nếu chưa
        khoá nào vượt hạn; False (không ghi) nếu đã vượt. Tránh hai request song song cùng
        lọt qua `blocked()` rồi mới `fail()`."""
        t = time.monotonic()
        with self._lock:
            if any(self._count(k, t) >= self._max for k in keys):
                return False
            for k in keys:
                self._add(k, t)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._failures)


class SendLimiter:
    """Giới hạn thao tác gửi email (đăng ký, gửi lại thư xác minh, quên mật khẩu, lời mời):
    tối đa `per_target` lần cho mỗi người nhận và `per_ip` lần cho mỗi IP trong `window`
    giây. Chống dùng hệ thống để spam hộp thư người khác và dò token."""

    def __init__(self, per_target: int, per_ip: int, window_seconds: float,
                 max_keys: int = DEFAULT_MAX_KEYS) -> None:
        self._target = LoginLimiter(per_target, window_seconds, max_keys)
        self._ip = LoginLimiter(per_ip, window_seconds, max_keys)
        # Một khoá chung cho cả hai bộ đếm: kiểm và ghi là một bước.
        self._lock = threading.Lock()

    def allow(self, target: str, ip: str) -> bool:
        """Ghi nhận một lần gửi; False (không ghi) nếu đã vượt hạn mức."""
        with self._lock:
            if self._target.blocked(target) or self._ip.blocked(ip):
                return False
            self._target.fail(target)
            self._ip.fail(ip)
            return True
