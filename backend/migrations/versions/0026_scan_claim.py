"""Chiếm lượt quét nguyên tử: `repos.scanning_started_at`

Hai request quét cùng một repo cùng lúc từng cùng đọc `status != scanning` rồi cùng chạy, ghi
đè đồ thị của nhau. Nay lượt quét chiếm repo bằng một câu UPDATE có điều kiện; cột này cho
biết lúc chiếm để lượt quét bị chết giữa chừng (status kẹt ở 'scanning') tự hết hạn.

Repo đang kẹt 'scanning' có từ trước migration có cột này NULL, được coi là đã hết hạn.

Revision ID: 0026_scan_claim
Revises: 0025_plan_period
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_scan_claim"
down_revision: str | None = "0025_plan_period"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("repos", sa.Column("scanning_started_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("repos", "scanning_started_at")
