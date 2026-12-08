"""Giữ cho so sánh commit không làm cạn máy chủ: mỗi lượt quét hai commit tốn vài chục giây,
nhiều bộ nhớ và một thư mục tạm.

- Giới hạn đồng thời: tối đa `slots` lượt trên cả tiến trình và `per_tenant` lượt cho mỗi
  workspace, nên một workspace không chiếm hết chỗ của workspace khác.
- Gộp request trùng (single-flight): nhiều người cùng so một cặp commit thì chỉ một lượt chạy,
  những người còn lại chờ rồi lấy kết quả đã có.
- Bộ đệm có hạn tuổi (`ttl`) và hạn số mục; chỉ chứa id node, tên, đường dẫn, số dòng.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Hashable, Iterator
from contextlib import contextmanager


class CompareBusyError(Exception):
    """Hết chỗ chạy so sánh (toàn máy chủ hoặc riêng workspace); thử lại sau."""


class CompareGuard:
    def __init__(self, slots: int = 2, per_tenant: int = 1, ttl: float = 3600.0,
                 max_items: int = 64) -> None:
        self._slots, self._per_tenant = slots, per_tenant
        self._ttl, self._max_items = ttl, max_items
        self._lock = threading.Lock()
        self._running = 0
        self._by_tenant: dict[str, int] = {}
        self._cache: OrderedDict[Hashable, tuple[float, dict[str, object]]] = OrderedDict()
        self._key_locks: dict[Hashable, tuple[threading.Lock, int]] = {}

    def get(self, key: Hashable) -> dict[str, object] | None:
        with self._lock:
            hit = self._cache.get(key)
            if hit is None:
                return None
            if time.monotonic() >= hit[0]:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return hit[1]

    def put(self, key: Hashable, value: dict[str, object]) -> None:
        with self._lock:
            self._cache[key] = (time.monotonic() + self._ttl, value)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_items:
                self._cache.popitem(last=False)

    @contextmanager
    def single_flight(self, key: Hashable) -> Iterator[None]:
        """Chỉ một luồng giữ `key` tại một thời điểm; luồng vào sau nên kiểm lại bộ đệm."""
        with self._lock:
            lock, users = self._key_locks.get(key, (threading.Lock(), 0))
            self._key_locks[key] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self._lock:
                lock, users = self._key_locks[key]
                if users <= 1:
                    del self._key_locks[key]
                else:
                    self._key_locks[key] = (lock, users - 1)

    @contextmanager
    def slot(self, tenant: str) -> Iterator[None]:
        with self._lock:
            if self._running >= self._slots or self._by_tenant.get(tenant, 0) >= self._per_tenant:
                raise CompareBusyError
            self._running += 1
            self._by_tenant[tenant] = self._by_tenant.get(tenant, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                self._running -= 1
                left = self._by_tenant[tenant] - 1
                if left:
                    self._by_tenant[tenant] = left
                else:
                    del self._by_tenant[tenant]
