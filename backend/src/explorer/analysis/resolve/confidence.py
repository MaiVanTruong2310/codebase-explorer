"""Gắn mức tin cậy cho cạnh CALLS theo cách lời gọi được resolve.

- high: tìm qua phạm vi, import, self/super, `from x import *`, thẻ JSX `<Comp />` tìm qua
  phạm vi hoặc import (TS/JS).
- medium: suy kiểu nhẹ (`x = Foo(); x.m()`, `Foo().m()`) hoặc đoán theo tên toàn repo
  nhưng chỉ có một ứng viên.
- low: nhiều ứng viên cùng tên (ambiguous), mỗi ứng viên thành một cạnh; hoặc đoán theo
  tên method trùng method builtin (`items.append()` khớp `Store.append` duy nhất trong repo,
  nhưng nhiều khả năng là list.append).

Mức tin cậy chưa được kiểm chứng bằng nhãn thủ công (xem spike/week1-treesitter/ACCURACY.md).
"""

from __future__ import annotations

from .call_resolver import AMBIGUOUS, RESOLVED, Resolution

HIGH = "high"
MEDIUM = "medium"
LOW = "low"
LEVELS = (HIGH, MEDIUM, LOW)

_HIGH_VIA = frozenset({"scope", "import", "self", "super", "star_import", "jsx"})


def confidence(res: Resolution) -> str | None:
    """Mức tin cậy của cạnh, hoặc None nếu lời gọi không tạo cạnh trong repo."""
    if res.kind == RESOLVED:
        if res.shadows_builtin:
            return LOW
        return HIGH if res.via in _HIGH_VIA else MEDIUM
    if res.kind == AMBIGUOUS:
        return LOW
    return None


def rank(level: str) -> int:
    """Số lớn hơn là tin cậy hơn, dùng khi gộp nhiều lời gọi thành một cạnh."""
    return len(LEVELS) - LEVELS.index(level)
