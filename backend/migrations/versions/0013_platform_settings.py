"""Cài đặt nền tảng (bảng platform_settings), dùng cho chế độ bảo trì

Một dòng mỗi cài đặt (`key`), giá trị JSON. Không thuộc workspace nào; chỉ Operator đổi
được qua /api/ops (ops/maintenance.py). Bật RLS như các bảng khác: chỉ backend đọc ghi.

Revision ID: 0013_platform_settings
Revises: 0012_audit_events
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0013_platform_settings"
down_revision: str | None = "0012_audit_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE platform_settings ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("platform_settings")
