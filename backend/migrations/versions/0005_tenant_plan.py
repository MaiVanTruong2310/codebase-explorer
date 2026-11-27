"""tenants: cột plan (gói dịch vụ: starter, pro, teams, enterprise)

Workspace đã có trước migration này được đặt gói Pro để không mất tính năng đang dùng;
workspace tạo sau đó mặc định Starter.

Revision ID: 0005_tenant_plan
Revises: 0004_node_is_test
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_tenant_plan"
down_revision: str | None = "0004_node_is_test"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLANS = ("starter", "pro", "teams", "enterprise")


def upgrade() -> None:
    # server_default 'pro' điền cho các hàng đã có, sau đó đổi mặc định thành 'starter'.
    op.add_column("tenants", sa.Column("plan", sa.String(20), nullable=False,
                                       server_default="pro"))
    op.alter_column("tenants", "plan", server_default="starter")
    allowed = ", ".join(f"'{p}'" for p in PLANS)
    op.create_check_constraint("ck_tenants_plan", "tenants", f"plan IN ({allowed})")


def downgrade() -> None:
    op.drop_constraint("ck_tenants_plan", "tenants", type_="check")
    op.drop_column("tenants", "plan")
