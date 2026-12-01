"""Kỳ hạn gói trả phí: ngày đăng ký, ngày hết hạn, chu kỳ, số seat (billing/period.py)

- `tenants.plan_started_at`: ngày bắt đầu dùng gói hiện tại; giữ nguyên qua các lần gia hạn.
- `tenants.plan_expires_at`: hết kỳ đã trả. NULL là gói không có kỳ hạn (Starter, Enterprise
  theo hợp đồng, hoặc gói trả phí có từ trước khi có kỳ hạn).
- `tenants.plan_cycle`, `tenants.plan_seats`: chu kỳ và số seat của lần trả gần nhất.
- `plan_requests.period_start`, `plan_requests.period_end`: kỳ được cấp khi Operator duyệt.

Workspace trả phí có sẵn trước migration này giữ `plan_expires_at` NULL (không tự hết hạn).

Revision ID: 0025_plan_period
Revises: 0024_enterprise_policy
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_plan_period"
down_revision: str | None = "0024_enterprise_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("plan_started_at", sa.DateTime(timezone=True)))
    op.add_column("tenants", sa.Column("plan_expires_at", sa.DateTime(timezone=True)))
    op.add_column("tenants", sa.Column("plan_cycle", sa.String(10)))
    op.add_column("tenants", sa.Column("plan_seats", sa.Integer()))
    op.create_check_constraint("ck_tenants_plan_cycle", "tenants",
                               "plan_cycle IS NULL OR plan_cycle IN ('monthly', 'annual')")
    # Lệnh quét hết hạn (cli expire-plans) chỉ đọc các dòng có kỳ hạn.
    op.create_index("ix_tenants_plan_expires_at", "tenants", ["plan_expires_at"],
                    postgresql_where=sa.text("plan_expires_at IS NOT NULL"))
    op.add_column("plan_requests", sa.Column("period_start", sa.DateTime(timezone=True)))
    op.add_column("plan_requests", sa.Column("period_end", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("plan_requests", "period_end")
    op.drop_column("plan_requests", "period_start")
    op.drop_index("ix_tenants_plan_expires_at", table_name="tenants")
    op.drop_constraint("ck_tenants_plan_cycle", "tenants", type_="check")
    op.drop_column("tenants", "plan_seats")
    op.drop_column("tenants", "plan_cycle")
    op.drop_column("tenants", "plan_expires_at")
    op.drop_column("tenants", "plan_started_at")
