"""Hợp đồng chung giữa pipeline và từng ngôn ngữ.

Ý tưởng "mỗi ngôn ngữ là một thành phần đăng ký theo đuôi file, pipeline không biết chi tiết
ngôn ngữ" lấy cảm hứng từ codebase-memory-mcp (https://github.com/DeusData/codebase-memory-mcp),
xem `docs/reference-codebase-memory-mcp.md`. Cách cắt ranh giới ở đây là tự thiết kế: phần dùng
chung giữa các ngôn ngữ là `GraphBuilder` (đầu ra), không phải biểu diễn trung gian, vì IR của
Python (module có chấm, package `__init__`, `import *`) không hợp với Java hay TS.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from ..graph import GraphBuilder


@dataclass(frozen=True, slots=True)
class SourceText:
    """Nội dung một file đã đọc. Chỉ sống trong lúc quét, không được lưu hay ghi ra kết quả."""

    rel_path: str  # dạng posix, tương đối với gốc repo
    data: bytes


class Language(Protocol):
    """Một họ ngôn ngữ: tự parse, tự resolve, rồi thêm node và cạnh vào builder.

    Lời gọi chỉ được resolve trong cùng họ ngôn ngữ: mỗi họ có index định nghĩa riêng, nên
    `save()` trong Python không bao giờ nối tới `save` của Java.
    """

    @property
    def name(self) -> str: ...

    @property
    def extensions(self) -> frozenset[str]: ...

    @property
    def skip_dirs(self) -> frozenset[str]:
        """Thư mục chỉ bỏ qua với ngôn ngữ này (ví dụ `target/` của Maven), ngoài SKIP_DIRS
        chung của discover."""
        ...

    def contribute(self, sources: Sequence[SourceText], builder: GraphBuilder) -> None:
        """`sources` theo thứ tự ổn định của discover. Chỉ được gọi khi có ít nhất một file."""
        ...
