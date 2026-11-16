"""nodes: thêm cột decorators (tên decorator của class/hàm, không kèm đối số)

Revision ID: 0002_node_decorators
Revises: 0001_core_graph
Create Date: 2026-10-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_node_decorators"
down_revision: str | None = "0001_core_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Đồ thị đã quét trước đó có decorators rỗng cho tới khi quét lại.
    op.add_column("nodes", sa.Column("decorators", postgresql.ARRAY(sa.Text()), nullable=False,
                                     server_default="{}"))


def downgrade() -> None:
    op.drop_column("nodes", "decorators")
