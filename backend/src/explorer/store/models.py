"""Mô hình dữ liệu của core: tenant, người dùng, repo và đồ thị (node, cạnh, ref).

Mọi bảng có `tenant_id`. Bảng đồ thị dùng khóa ghép (tenant_id, repo_id, ...) nên một
cạnh không thể trỏ sang node của repo hay tenant khác.
Không lưu nội dung code, chỉ lưu tên, đường dẫn tương đối và số dòng.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    # Gói dịch vụ, xem core.plans. Workspace mới bắt đầu ở Starter.
    plan: Mapped[str] = mapped_column(String(20), default="starter",
                                      server_default="starter")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    role: Mapped[str] = mapped_column(String(20))  # admin | developer
    password_hash: Mapped[str | None] = mapped_column(Text)  # None khi chưa có auth
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class Repo(Base):
    __tablename__ = "repos"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "id"),  # đích của khóa ngoại ghép từ bảng đồ thị
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    source_path: Mapped[str] = mapped_column(Text)  # core: thư mục cục bộ
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Đồ thị hiện có được dựng từ commit nào (None nếu thư mục không phải repo git) và bởi
    # phiên bản pipeline nào. Cho biết kết quả truy vấn mô tả mã nguồn ở thời điểm nào.
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    pipeline_version: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class Node(Base):
    __tablename__ = "nodes"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        Index("ix_nodes_parent", "tenant_id", "repo_id", "parent_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)  # xem explorer.analysis.graph
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(Text)
    qualname: Mapped[str | None] = mapped_column(Text)
    line: Mapped[int | None] = mapped_column(Integer)
    end_line: Mapped[int | None] = mapped_column(Integer)
    has_error: Mapped[bool] = mapped_column(Boolean, default=False)
    # Tên decorator (không kèm đối số), ví dụ ["mcp.tool"]; rỗng với thư mục và file.
    # Bài test của pytest hoặc unittest, tính lúc quét (explorer.analysis.test_detection).
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    decorators: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list,
                                                  server_default="{}")


class Edge(Base):
    __tablename__ = "edges"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "repo_id", "target_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        # Tìm ngược (ai gọi X) cho impact.
        Index("ix_edges_target", "tenant_id", "repo_id", "target_id", "kind"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    target_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # CALLS | IMPORTS | MCP_CALLS | DISPATCHES (xem explorer.analysis.graph)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    confidence: Mapped[str | None] = mapped_column(String(8))  # high | medium | low
    lines: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)


class Ref(Base):
    """Lời gọi ambiguous có quá nhiều ứng viên để vẽ thành cạnh."""

    __tablename__ = "refs"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                             ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                             ondelete="CASCADE"),
        Index("ix_refs_source", "tenant_id", "repo_id", "source_id"),
        Index("ix_refs_candidates", "candidates", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column()
    repo_id: Mapped[uuid.UUID] = mapped_column()
    source_id: Mapped[str] = mapped_column(Text)
    line: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    via: Mapped[str] = mapped_column(String(32))
    candidates: Mapped[list[str]] = mapped_column(ARRAY(Text))
