"""Dạng dữ liệu vào/ra của so sánh commit (analysis/compare.py, worker/commit_compare.py)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class CommitOut(BaseModel):
    sha: str
    title: str
    author: str | None = None
    committed_at: str | None = None


class CommitsOut(BaseModel):
    ref: str | None  # nhánh đã chọn; None là nhánh mặc định của repo
    commits: list[CommitOut]


class ChangedNodeOut(BaseModel):
    node_id: str
    change: Literal["added", "modified", "removed"]
    kind: str
    name: str
    path: str
    line: int | None = None


class ImpactedNodeOut(BaseModel):
    node_id: str
    kind: str
    name: str
    path: str
    line: int | None = None
    distance: int
    is_test: bool


class CompareOut(BaseModel):
    """Hàm, method, class đổi giữa hai commit và nơi gọi chúng. Chỉ có đường dẫn, tên và số
    dòng; không chứa mã nguồn."""

    base: str
    head: str
    counts: dict[str, int]
    truncated: bool
    changed_truncated: bool = False
    depth: int
    changed: list[ChangedNodeOut]
    impacted: list[ImpactedNodeOut]
    limitations: list[str]
    cached: bool = False
