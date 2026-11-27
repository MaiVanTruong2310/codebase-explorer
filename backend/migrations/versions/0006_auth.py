"""auth: phiên, lời mời, danh tính GitHub/Google, quyền repo; sửa users và repos

Thiết kế: docs/design/auth-and-access.md (cách A, chừa chỗ cho cách C).

Revision ID: 0006_auth
Revises: 0005_tenant_plan
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0006_auth"
down_revision: str | None = "0005_tenant_plan"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def _ts(name: str, nullable: bool = True, default: bool = False) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=_NOW if default else None)


def upgrade() -> None:
    # users: email so khớp không phân biệt hoa thường; thêm hồ sơ và thời điểm đăng nhập.
    op.execute("UPDATE users SET email = lower(email)")
    op.drop_constraint("users_email_key", "users", type_="unique")
    op.create_index("ux_users_email_lower", "users", [sa.text("lower(email)")], unique=True)
    op.add_column("users", sa.Column("name", sa.String(200), nullable=False,
                                     server_default=""))
    op.add_column("users", sa.Column("job_title", sa.String(200)))
    op.add_column("users", _ts("updated_at"))
    op.add_column("users", _ts("last_login_at"))
    op.create_unique_constraint("uq_users_tenant_id_id", "users", ["tenant_id", "id"])
    op.create_check_constraint("ck_users_role", "users", "role IN ('admin', 'developer')")

    op.add_column("repos", sa.Column("access_mode", sa.String(16), nullable=False,
                                     server_default="tenant"))
    op.create_check_constraint("ck_repos_access_mode", "repos",
                               "access_mode IN ('tenant', 'manual', 'github')")

    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("user_agent", sa.String(300)),
        _ts("created_at", nullable=False, default=True),
        _ts("last_seen_at", nullable=False, default=True),
        _ts("expires_at", nullable=False),
        _ts("revoked_at"),
        sa.ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                                ondelete="CASCADE"),
    )
    op.create_index("ix_sessions_user_active", "sessions", ["user_id"],
                    postgresql_where=sa.text("revoked_at IS NULL"))

    op.create_table(
        "invites",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("job_title", sa.String(200)),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        _ts("created_at", nullable=False, default=True),
        _ts("expires_at", nullable=False),
        _ts("accepted_at"),
        _ts("revoked_at"),
        sa.CheckConstraint("role IN ('admin', 'developer')", name="ck_invites_role"),
    )
    op.create_index("ux_invites_pending_email", "invites",
                    ["tenant_id", sa.text("lower(email)")], unique=True,
                    postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"))

    op.create_table(
        "user_identities",
        sa.Column("provider", sa.String(16), primary_key=True),
        sa.Column("provider_user_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("login", sa.String(100), nullable=False),
        _ts("created_at", nullable=False, default=True),
        _ts("last_login_at"),
        sa.ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "provider"),
        sa.CheckConstraint("provider IN ('github', 'google')",
                           name="ck_user_identities_provider"),
    )

    op.create_table(
        "repo_access",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("repo_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("source", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("granted_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        _ts("created_at", nullable=False, default=True),
        _ts("synced_at"),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("role IN ('viewer', 'maintainer')", name="ck_repo_access_role"),
        sa.CheckConstraint("source IN ('manual', 'github')", name="ck_repo_access_source"),
    )
    op.create_index("ix_repo_access_user", "repo_access", ["tenant_id", "user_id"])


def downgrade() -> None:
    op.drop_table("repo_access")
    op.drop_table("user_identities")
    op.drop_table("invites")
    op.drop_table("sessions")
    op.drop_constraint("ck_repos_access_mode", "repos", type_="check")
    op.drop_column("repos", "access_mode")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_constraint("uq_users_tenant_id_id", "users", type_="unique")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "updated_at")
    op.drop_column("users", "job_title")
    op.drop_column("users", "name")
    op.drop_index("ux_users_email_lower", table_name="users")
    op.create_unique_constraint("users_email_key", "users", ["email"])
