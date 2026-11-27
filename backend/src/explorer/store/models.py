"""Mô hình dữ liệu của core: tenant, người dùng, phiên, lời mời, repo, quyền repo và đồ thị
(node, cạnh, ref). Thiết kế auth: docs/design/auth-and-access.md.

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
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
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


ROLES = ("admin", "developer")
REPO_ROLES = ("viewer", "maintainer")
# tenant: mọi thành viên thấy; manual: admin và người có dòng repo_access;
# github: theo quyền trên GitHub (cách C, chưa làm; hiện chỉ admin thấy).
ACCESS_MODES = ("tenant", "manual", "github")
ACCESS_SOURCES = ("manual", "github")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    """Email luôn lưu dạng chữ thường; index unique trên lower(email) chặn trùng lặp."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),  # đích của khóa ngoại ghép từ bảng auth
        CheckConstraint(_in("role", ROLES), name="ck_users_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 index=True)
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    job_title: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # admin | developer
    # None khi tài khoản chỉ đăng nhập bằng GitHub, hoặc là tài khoản test.
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        onupdate=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("ux_users_email_lower", func.lower(User.email), unique=True)


class AuthSession(Base):
    """Phiên đăng nhập web. Cookie chứa token gốc; DB chỉ lưu SHA-256 của token."""

    __tablename__ = "sessions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             ondelete="CASCADE"),
        Index("ix_sessions_user_active", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column()
    user_id: Mapped[uuid.UUID] = mapped_column()
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                   server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invite(Base):
    """Lời mời vào tenant. Link chứa token gốc; DB chỉ lưu SHA-256. Gắn với một email."""

    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint(_in("role", ROLES), name="ck_invites_role"),
        Index("ux_invites_pending_email", "tenant_id", text("lower(email)"), unique=True,
              postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    job_title: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserIdentity(Base):
    """Danh tính bên ngoài (GitHub, Google) gắn với user. Khoá là id cố định của nhà cung
    cấp (id số của GitHub, `sub` của Google), không đổi khi người dùng đổi tên hay email.
    Không lưu token của nhà cung cấp. `login`: username GitHub, hoặc email với Google."""

    __tablename__ = "user_identities"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             ondelete="CASCADE"),
        UniqueConstraint("user_id", "provider"),
        CheckConstraint(_in("provider", ("github", "google")),
                        name="ck_user_identities_provider"),
    )

    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    provider_user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column()
    user_id: Mapped[uuid.UUID] = mapped_column()
    login: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Repo(Base):
    __tablename__ = "repos"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "id"),  # đích của khóa ngoại ghép từ bảng đồ thị
        CheckConstraint(_in("access_mode", ACCESS_MODES), name="ck_repos_access_mode"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    access_mode: Mapped[str] = mapped_column(String(16), default="tenant",
                                             server_default="tenant")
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


class RepoAccess(Base):
    """Quyền xem repo của một user, dùng khi `repos.access_mode = 'manual'`.

    `source = 'github'` dành cho cách C: đồng bộ từ GitHub chỉ ghi và xoá dòng của nó.
    """

    __tablename__ = "repo_access"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             ondelete="CASCADE"),
        CheckConstraint(_in("role", REPO_ROLES), name="ck_repo_access_role"),
        CheckConstraint(_in("source", ACCESS_SOURCES), name="ck_repo_access_source"),
        Index("ix_repo_access_user", "tenant_id", "user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    repo_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    source: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
