"""Yêu cầu nâng gói qua chuyển khoản VietQR, Operator duyệt

- `plan_requests`: owner tạo yêu cầu kèm số tiền và mã nội dung chuyển khoản; chỉ Operator
  duyệt mới đổi `tenants.plan` (billing/plan_requests.py).
- Mỗi workspace tối đa một yêu cầu đang chờ (unique index có điều kiện).
- Bật RLS như các bảng khác: chỉ backend đọc ghi được.

Revision ID: 0017_plan_requests
Revises: 0016_login_ips
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_plan_requests"
down_revision: str | None = "0016_login_ips"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plan_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("from_plan", sa.String(20), nullable=False),
        sa.Column("to_plan", sa.String(20), nullable=False),
        sa.Column("cycle", sa.String(10), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("reference", sa.String(20), nullable=False, unique=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("operator_note", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')",
                           name="ck_plan_requests_status"),
        sa.CheckConstraint("cycle IN ('monthly', 'annual')", name="ck_plan_requests_cycle"),
        sa.CheckConstraint("amount_vnd > 0 AND seats > 0", name="ck_plan_requests_positive"),
    )
    op.create_index("uq_plan_requests_one_pending", "plan_requests", ["tenant_id"],
                    unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_index("ix_plan_requests_status", "plan_requests", ["status", "created_at"])
    op.execute("ALTER TABLE plan_requests ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_plan_requests_status", "plan_requests")
    op.drop_index("uq_plan_requests_one_pending", "plan_requests")
    op.drop_table("plan_requests")
