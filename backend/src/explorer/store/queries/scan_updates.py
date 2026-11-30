"""Node thêm, sửa, xoá ở lần quét gần nhất so với lần trước (bảng scan_changes, ghi bởi
worker/scan_changes.py).

Khác `changes.py` (từ diff do người gọi đưa vào ra vùng ảnh hưởng): truy vấn này chỉ đọc kết
quả so sánh hai lần quét đã lưu sẵn, không tính lại gì.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select

from ...core.errors import InvalidQueryError
from ...tenancy import RepoScope
from ..models import SCAN_CHANGE_KINDS, ScanChange

MAX_ITEMS = 2000

SCAN_CHANGE_LIMITATIONS: tuple[str, ...] = (
    "Đổi tên hoặc chuyển một hàm sang file khác hiện thành một node xoá và một node thêm.",
    "Sửa comment hay docstring cũng tính là sửa; thụt lề lại và dòng trống thì không.",
    "Sửa một method thì class và file chứa nó cũng tính là sửa.",
)
NO_HASH_LIMITATION = ("Lần quét trước dựng bằng pipeline cũ chưa có hash thân node, nên lần này "
                      "chỉ biết node thêm và xoá, chưa biết node nào đã sửa.")
PIPELINE_LIMITATION = ("Hai lần quét dùng hai phiên bản pipeline khác nhau; một phần thay đổi "
                       "có thể do pipeline đổi chứ không phải do code đổi.")


@dataclass(frozen=True, slots=True)
class ScanChangeItem:
    node_id: str
    change: str
    kind: str
    name: str
    path: str
    line: int | None


@dataclass(frozen=True, slots=True)
class ScanUpdates:
    summary: dict[str, Any] | None
    items: list[ScanChangeItem]
    total: int  # số dòng khớp bộ lọc, có thể lớn hơn len(items)
    limitations: list[str] = field(default_factory=list)


def _limitations(summary: dict[str, Any] | None) -> list[str]:
    if not summary or summary.get("baseline"):
        return []
    found = list(SCAN_CHANGE_LIMITATIONS)
    if not summary.get("modified_known"):
        found.insert(0, NO_HASH_LIMITATION)
    if summary.get("from_pipeline") != summary.get("to_pipeline"):
        found.append(PIPELINE_LIMITATION)
    return found


def scan_updates(scope: RepoScope, changes: Sequence[str] = SCAN_CHANGE_KINDS,
                 limit: int = 500) -> ScanUpdates:
    bad = [c for c in changes if c not in SCAN_CHANGE_KINDS]
    if bad:
        raise InvalidQueryError(f"loại thay đổi không hợp lệ: {', '.join(bad)}")
    limit = max(1, min(limit, MAX_ITEMS))
    where = (ScanChange.tenant_id == scope.tenant_id, ScanChange.repo_id == scope.repo_id,
             ScanChange.change.in_(list(changes)))
    total = scope.session.scalar(select(func.count()).select_from(ScanChange).where(*where))
    rows = scope.session.scalars(select(ScanChange).where(*where)
                                 .order_by(ScanChange.path, ScanChange.line, ScanChange.node_id)
                                 .limit(limit)).all()
    summary = scope.repo.changes_summary
    return ScanUpdates(summary=summary,
                       items=[ScanChangeItem(r.node_id, r.change, r.kind, r.name, r.path, r.line)
                              for r in rows],
                       total=total or 0, limitations=_limitations(summary))
