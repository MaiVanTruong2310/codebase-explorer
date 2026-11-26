"""nodes: cột is_test (bài test của pytest hoặc unittest, tính lúc quét)

Revision ID: 0004_node_is_test
Revises: 0003_repo_scan_metadata
Create Date: 2026-11-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_node_is_test"
down_revision: str | None = "0003_repo_scan_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Đồ thị đã quét trước đó có is_test = false cho tới khi quét lại.
    op.add_column("nodes", sa.Column("is_test", sa.Boolean(), nullable=False,
                                     server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("nodes", "is_test")
