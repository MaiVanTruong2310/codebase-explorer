"""repos: commit và phiên bản pipeline của lần quét gần nhất

Revision ID: 0003_repo_scan_metadata
Revises: 0002_node_decorators
Create Date: 2026-11-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_repo_scan_metadata"
down_revision: str | None = "0002_node_decorators"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Repo đã quét trước đó có hai cột này rỗng cho tới khi quét lại.
    op.add_column("repos", sa.Column("commit_sha", sa.String(64), nullable=True))
    op.add_column("repos", sa.Column("pipeline_version", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("repos", "pipeline_version")
    op.drop_column("repos", "commit_sha")
