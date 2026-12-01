"""Công ty Enterprise: yêu cầu tư vấn, hợp đồng, domain, tài khoản managed, mật khẩu tạm

- `contact_leads`: yêu cầu từ trang Liên hệ, Operator xử lý.
- `tenant_contracts`: hạn mức theo hợp đồng của công ty Enterprise.
- `tenant_domains`: domain email đã xác minh của công ty.
- `users.account_kind` / `managed_tenant_id`: tài khoản do công ty cấp, khoá vào một công ty.
- `users.must_change_password` / `temp_password_expires_at`: mật khẩu tạm.

Thiết kế: docs/design/enterprise-plan.md. Bật RLS cho bảng mới như các bảng khác.

Revision ID: 0022_enterprise_company
Revises: 0021_teams_family
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_enterprise_company"
down_revision: str | None = "0021_teams_family"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("account_kind", sa.String(16), nullable=False,
                                     server_default="personal"))
    op.add_column("users", sa.Column("managed_tenant_id", sa.Uuid(),
                                     sa.ForeignKey("tenants.id", ondelete="CASCADE")))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False,
                                     server_default=sa.text("false")))
    op.add_column("users", sa.Column("temp_password_expires_at",
                                     sa.DateTime(timezone=True)))
    op.create_check_constraint("ck_users_account_kind", "users",
                               "account_kind IN ('personal', 'managed')")
    op.create_check_constraint("ck_users_managed_tenant", "users",
                               "(account_kind = 'managed') = (managed_tenant_id IS NOT NULL)")
    op.create_index("ix_users_managed_tenant", "users", ["managed_tenant_id"],
                    postgresql_where=sa.text("managed_tenant_id IS NOT NULL"))

    op.create_table(
        "contact_leads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("topic", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("company", sa.String(200)),
        sa.Column("size", sa.String(32)),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="new"),
        sa.Column("operator_note", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("topic IN ('enterprise', 'teams', 'support', 'security')",
                           name="ck_contact_leads_topic"),
        sa.CheckConstraint("status IN ('new', 'contacted', 'closed')",
                           name="ck_contact_leads_status"),
    )
    op.create_index("ix_contact_leads_status", "contact_leads", ["status", "created_at"])

    op.create_table(
        "tenant_contracts",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("seat_limit", sa.Integer()),
        sa.Column("repo_limit", sa.Integer()),
        sa.Column("max_files", sa.Integer()),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("temp_password_ttl_hours", sa.Integer(), nullable=False,
                  server_default=sa.text("72")),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("seat_limit IS NULL OR seat_limit >= 1", name="ck_contract_seats"),
        sa.CheckConstraint("repo_limit IS NULL OR repo_limit >= 1", name="ck_contract_repos"),
        sa.CheckConstraint("max_files IS NULL OR max_files >= 1", name="ck_contract_files"),
        sa.CheckConstraint("temp_password_ttl_hours BETWEEN 1 AND 168", name="ck_contract_ttl"),
    )

    op.create_table(
        "tenant_domains",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("domain", sa.String(255), primary_key=True),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verified_by", sa.String(10)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("verified_by IN ('operator', 'dns')", name="ck_tenant_domains_by"),
    )
    op.create_index("ux_tenant_domains_domain", "tenant_domains", ["domain"], unique=True)

    for table in ("contact_leads", "tenant_contracts", "tenant_domains"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("tenant_domains")
    op.drop_table("tenant_contracts")
    op.drop_index("ix_contact_leads_status", "contact_leads")
    op.drop_table("contact_leads")
    op.drop_index("ix_users_managed_tenant", "users")
    op.drop_constraint("ck_users_managed_tenant", "users")
    op.drop_constraint("ck_users_account_kind", "users")
    op.drop_column("users", "temp_password_expires_at")
    op.drop_column("users", "must_change_password")
    op.drop_column("users", "managed_tenant_id")
    op.drop_column("users", "account_kind")
