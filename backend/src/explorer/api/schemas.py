"""Dạng dữ liệu vào/ra của API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Confidence = Literal["high", "medium", "low"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MeOut(_Out):
    id: uuid.UUID
    email: str
    role: str
    tenant_id: uuid.UUID
    auth: Literal["test-account"] = "test-account"


class RepoOut(_Out):
    id: uuid.UUID
    name: str
    status: str
    error: str | None
    stats: dict[str, Any] | None
    scanned_at: datetime | None
    created_at: datetime


class RepoCreate(BaseModel):
    path: str = Field(min_length=1, description="thư mục repo trên máy chạy backend")
    name: str | None = Field(default=None, min_length=1, max_length=200)


class NodeOut(_Out):
    id: str
    kind: str
    name: str
    path: str
    parent_id: str | None
    qualname: str | None
    line: int | None
    end_line: int | None
    has_error: bool
    has_children: bool | None = None
    decorators: list[str] = []
    entry_decorator: str | None = None  # xem NodeInfo.entry_decorator


class EdgeOut(_Out):
    source: str
    target: str
    kind: str
    confidence: str | None
    lines: list[int]


class RefOut(_Out):
    source: str
    line: int
    name: str
    via: str
    candidates: list[str]


class GraphOut(BaseModel):
    center: NodeOut
    members: list[str]  # center và node con được tính làm điểm xuất phát (class, file)
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    refs: list[RefOut]


class ImpactItemOut(BaseModel):
    node: NodeOut
    distance: int


class ImpactOut(BaseModel):
    root: NodeOut
    depth: int
    min_confidence: str
    changed_count: int
    affected_total: int
    affected: list[ImpactItemOut]  # tối đa `limit`, gần nhất trước
    possible_refs_total: int
    possible_refs: list[RefOut]  # tối đa `limit`
    truncated: bool


class CodeOut(_Out):
    path: str
    start_line: int
    end_line: int
    text: str
    truncated: bool
