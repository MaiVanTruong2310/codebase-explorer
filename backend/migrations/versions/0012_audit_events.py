"""Nhật ký hoạt động (bảng audit_events)

Ghi các thay đổi về thành viên, lời mời, workspace, repo và mật khẩu (auth/audit.py).
`tenant_id` NULL là sự kiện của tài khoản. Xoá workspace thì xoá nhật ký của nó; xoá tài
khoản thì chỉ bỏ liên kết tới tài khoản đó.

Bật RLS như các bảng khác (0010, 0011): chỉ backend đọc ghi được.

Revision ID: 0012_audit_events
Revises: 0011_email_verification
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0012_audit_events"
down_revision: str | None = "0011_email_verification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("target_user_id", sa.Uuid(),
                  sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("details", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("ip", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.create_index("ix_audit_events_tenant", "audit_events",
                    ["tenant_id", sa.text("created_at DESC"), sa.text("id DESC")])
    op.create_index("ix_audit_events_target", "audit_events",
                    ["target_user_id", sa.text("created_at DESC")])
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_audit_events_target", "audit_events")
    op.drop_index("ix_audit_events_tenant", "audit_events")
    op.drop_table("audit_events")
