"""core: tenant, người dùng, repo, đồ thị (node, cạnh, ref)

Revision ID: 0001_core_graph
Revises:
Create Date: 2026-10-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_core_graph"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW,
                  nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("password_hash", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW,
                  nullable=False),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_table(
        "repos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("stats", postgresql.JSONB()),
        sa.Column("scanned_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW,
                  nullable=False),
        sa.UniqueConstraint("tenant_id", "name"),
        sa.UniqueConstraint("tenant_id", "id"),
    )
    op.create_table(
        "nodes",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("repo_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.Text()),
        sa.Column("qualname", sa.Text()),
        sa.Column("line", sa.Integer()),
        sa.Column("end_line", sa.Integer()),
        sa.Column("has_error", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                                ondelete="CASCADE"),
    )
    op.create_index("ix_nodes_parent", "nodes", ["tenant_id", "repo_id", "parent_id"])
    op.create_table(
        "edges",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("repo_id", sa.Uuid(), primary_key=True),
        sa.Column("source_id", sa.Text(), primary_key=True),
        sa.Column("target_id", sa.Text(), primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("confidence", sa.String(8)),
        sa.Column("lines", postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                                ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id", "target_id"],
                                ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                                ondelete="CASCADE"),
    )
    op.create_index("ix_edges_target", "edges", ["tenant_id", "repo_id", "target_id", "kind"])
    op.create_table(
        "refs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("repo_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("via", sa.String(32), nullable=False),
        sa.Column("candidates", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id", "source_id"],
                                ["nodes.tenant_id", "nodes.repo_id", "nodes.id"],
                                ondelete="CASCADE"),
    )
    op.create_index("ix_refs_source", "refs", ["tenant_id", "repo_id", "source_id"])
    op.create_index("ix_refs_candidates", "refs", ["candidates"], postgresql_using="gin")


def downgrade() -> None:
    for table in ("refs", "edges", "nodes", "repos", "users", "tenants"):
        op.drop_table(table)
