"""memberships: một tài khoản thuộc nhiều workspace (mô hình tổ chức kiểu Supabase)

- Bảng mới `memberships(tenant_id, user_id, role, is_active)`, vai trò owner / admin /
  developer / read_only.
- Mỗi user cũ có một membership ở tenant cũ của mình với vai trò cũ; ở mỗi tenant, admin
  tạo sớm nhất (hoặc user tạo sớm nhất nếu tenant không có admin) thành owner.
- `users` bỏ `tenant_id` và `role`. `sessions.tenant_id` thành workspace đang chọn (cho phép
  NULL). `user_identities` bỏ `tenant_id`. `repo_access` trỏ khoá ngoại sang `memberships`.
- `invites.role` nhận admin / developer / read_only.

Downgrade chỉ giữ được một workspace cho mỗi tài khoản (membership tạo sớm nhất); vai trò
owner thành admin, read_only thành developer.

Revision ID: 0009_workspace_memberships
Revises: 0008_repo_github_source
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_workspace_memberships"
down_revision: str | None = "0008_repo_github_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "memberships",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("role IN ('owner', 'admin', 'developer', 'read_only')",
                           name="ck_memberships_role"),
    )
    op.create_index("ix_memberships_user", "memberships", ["user_id"])
    op.execute("""
        INSERT INTO memberships (tenant_id, user_id, role, is_active, created_at)
        SELECT tenant_id, id, role, is_active, created_at FROM users
    """)
    op.execute("""
        UPDATE memberships m SET role = 'owner'
        FROM (
            SELECT DISTINCT ON (tenant_id) tenant_id, user_id
            FROM memberships
            ORDER BY tenant_id, (role = 'admin') DESC, created_at, user_id
        ) first_owner
        WHERE m.tenant_id = first_owner.tenant_id AND m.user_id = first_owner.user_id
    """)

    # repo_access: khoá ngoại sang memberships.
    op.drop_constraint("repo_access_tenant_id_user_id_fkey", "repo_access", type_="foreignkey")
    op.create_foreign_key("repo_access_tenant_id_user_id_fkey", "repo_access", "memberships",
                          ["tenant_id", "user_id"], ["tenant_id", "user_id"],
                          ondelete="CASCADE")

    # sessions: tenant_id là workspace đang chọn.
    op.drop_constraint("sessions_tenant_id_user_id_fkey", "sessions", type_="foreignkey")
    op.alter_column("sessions", "tenant_id", nullable=True)
    op.create_foreign_key("sessions_tenant_id_fkey", "sessions", "tenants", ["tenant_id"],
                          ["id"], ondelete="SET NULL")
    op.create_foreign_key("sessions_user_id_fkey", "sessions", "users", ["user_id"], ["id"],
                          ondelete="CASCADE")

    # user_identities: danh tính thuộc tài khoản, không thuộc workspace.
    op.drop_constraint("user_identities_tenant_id_user_id_fkey", "user_identities",
                       type_="foreignkey")
    op.drop_column("user_identities", "tenant_id")
    op.create_foreign_key("user_identities_user_id_fkey", "user_identities", "users",
                          ["user_id"], ["id"], ondelete="CASCADE")

    # users: bỏ tenant và vai trò.
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_constraint("uq_users_tenant_id_id", "users", type_="unique")
    op.drop_index("ix_users_tenant_id", "users")
    op.drop_constraint("users_tenant_id_fkey", "users", type_="foreignkey")
    op.drop_column("users", "role")
    op.drop_column("users", "tenant_id")

    op.drop_constraint("ck_invites_role", "invites", type_="check")
    op.create_check_constraint("ck_invites_role", "invites",
                               "role IN ('admin', 'developer', 'read_only')")


def downgrade() -> None:
    op.execute("UPDATE invites SET role = 'developer' WHERE role = 'read_only'")
    op.drop_constraint("ck_invites_role", "invites", type_="check")
    op.create_check_constraint("ck_invites_role", "invites", "role IN ('admin', 'developer')")

    op.add_column("users", sa.Column("tenant_id", sa.Uuid(), nullable=True))
    op.add_column("users", sa.Column("role", sa.String(20), nullable=True))
    op.execute("""
        UPDATE users u SET tenant_id = m.tenant_id,
            role = CASE WHEN m.role IN ('owner', 'admin') THEN 'admin' ELSE 'developer' END
        FROM (
            SELECT DISTINCT ON (user_id) user_id, tenant_id, role
            FROM memberships ORDER BY user_id, created_at
        ) m
        WHERE u.id = m.user_id
    """)
    # Tài khoản không thuộc workspace nào không biểu diễn được ở schema cũ.
    op.execute("DELETE FROM users WHERE tenant_id IS NULL")
    op.alter_column("users", "tenant_id", nullable=False)
    op.alter_column("users", "role", nullable=False)
    op.create_foreign_key("users_tenant_id_fkey", "users", "tenants", ["tenant_id"], ["id"],
                          ondelete="CASCADE")
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_unique_constraint("uq_users_tenant_id_id", "users", ["tenant_id", "id"])
    op.create_check_constraint("ck_users_role", "users", "role IN ('admin', 'developer')")

    op.drop_constraint("user_identities_user_id_fkey", "user_identities", type_="foreignkey")
    op.add_column("user_identities", sa.Column("tenant_id", sa.Uuid(), nullable=True))
    op.execute("UPDATE user_identities i SET tenant_id = u.tenant_id FROM users u "
               "WHERE u.id = i.user_id")
    op.alter_column("user_identities", "tenant_id", nullable=False)
    op.create_foreign_key("user_identities_tenant_id_user_id_fkey", "user_identities", "users",
                          ["tenant_id", "user_id"], ["tenant_id", "id"], ondelete="CASCADE")

    op.drop_constraint("sessions_user_id_fkey", "sessions", type_="foreignkey")
    op.drop_constraint("sessions_tenant_id_fkey", "sessions", type_="foreignkey")
    op.execute("UPDATE sessions s SET tenant_id = u.tenant_id FROM users u "
               "WHERE u.id = s.user_id")
    op.alter_column("sessions", "tenant_id", nullable=False)
    op.create_foreign_key("sessions_tenant_id_user_id_fkey", "sessions", "users",
                          ["tenant_id", "user_id"], ["tenant_id", "id"], ondelete="CASCADE")

    op.drop_constraint("repo_access_tenant_id_user_id_fkey", "repo_access", type_="foreignkey")
    op.execute("DELETE FROM repo_access r WHERE NOT EXISTS (SELECT 1 FROM users u "
               "WHERE u.id = r.user_id AND u.tenant_id = r.tenant_id)")
    op.create_foreign_key("repo_access_tenant_id_user_id_fkey", "repo_access", "users",
                          ["tenant_id", "user_id"], ["tenant_id", "id"], ondelete="CASCADE")

    op.drop_index("ix_memberships_user", "memberships")
    op.drop_table("memberships")
