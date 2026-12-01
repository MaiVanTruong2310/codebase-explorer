"""Chính sách bảo mật, xác minh domain bằng DNS, nhắc hết hạn hợp đồng

- `tenant_policies`: bắt buộc MFA, thời gian tối đa của phiên (theo công ty).
- `tenant_domains.verify_token`: mã chứng minh sở hữu domain bằng bản ghi TXT. Chỉ domain đã xác
  minh mới duy nhất toàn hệ thống (index một phần), domain chưa xác minh không chiếm chỗ.
- `tenant_contracts.reminder_*`: đã gửi thư nhắc hết hạn chưa.

Thiết kế: docs/design/enterprise-plan.md. Bật RLS cho bảng mới.

Revision ID: 0023_enterprise_policy
Revises: 0022_access_groups
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_enterprise_policy"
down_revision: str | None = "0022_access_groups"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenant_policies",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("require_mfa", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("session_max_hours", sa.Integer()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("session_max_hours IS NULL OR session_max_hours BETWEEN 1 AND 720",
                           name="ck_tenant_policies_session"),
    )
    op.execute("ALTER TABLE tenant_policies ENABLE ROW LEVEL SECURITY")

    op.add_column("tenant_domains", sa.Column("verify_token", sa.String(64)))
    op.drop_index("ux_tenant_domains_domain", "tenant_domains")
    op.create_index("ux_tenant_domains_domain", "tenant_domains", ["domain"], unique=True,
                    postgresql_where=sa.text("verified_at IS NOT NULL"))

    for column in ("reminder_30_at", "reminder_7_at", "reminder_expired_at"):
        op.add_column("tenant_contracts", sa.Column(column, sa.DateTime(timezone=True)))


def downgrade() -> None:
    for column in ("reminder_expired_at", "reminder_7_at", "reminder_30_at"):
        op.drop_column("tenant_contracts", column)
    op.drop_index("ux_tenant_domains_domain", "tenant_domains")
    op.create_index("ux_tenant_domains_domain", "tenant_domains", ["domain"], unique=True)
    op.drop_column("tenant_domains", "verify_token")
    op.drop_table("tenant_policies")
