"""Nhóm thành viên và quyền repo theo nhóm (workspace Enterprise)

- `member_groups`: nhóm trong một workspace (tên duy nhất không phân biệt hoa thường).
- `member_group_members`: thành viên của nhóm; rời workspace thì rời nhóm (FK tới memberships).
- `repo_group_access`: quyền của cả nhóm trên một repo (viewer hoặc maintainer).

Thiết kế: docs/design/enterprise-plan.md mục 5. Bật RLS như các bảng khác.

Revision ID: 0022_access_groups
Revises: 0021_enterprise_company
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_access_groups"
down_revision: str | None = "0021_enterprise_company"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "member_groups",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute("CREATE UNIQUE INDEX ux_member_groups_name ON member_groups "
               "(tenant_id, lower(name))")

    op.create_table(
        "member_group_members",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("group_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id", "group_id"],
                                ["member_groups.tenant_id", "member_groups.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "user_id"],
                                ["memberships.tenant_id", "memberships.user_id"],
                                ondelete="CASCADE"),
    )
    op.create_index("ix_member_group_members_user", "member_group_members",
                    ["tenant_id", "user_id"])

    op.create_table(
        "repo_group_access",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("repo_id", sa.Uuid(), primary_key=True),
        sa.Column("group_id", sa.Uuid(), primary_key=True),
        sa.Column("role", sa.String(20), nullable=False, server_default="viewer"),
        sa.Column("granted_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "group_id"],
                                ["member_groups.tenant_id", "member_groups.id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("role IN ('viewer', 'maintainer')", name="ck_repo_group_access_role"),
    )
    op.create_index("ix_repo_group_access_group", "repo_group_access",
                    ["tenant_id", "group_id"])

    for table in ("member_groups", "member_group_members", "repo_group_access"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("repo_group_access")
    op.drop_table("member_group_members")
    op.drop_table("member_groups")
