"""mcp_tokens.family_created_at: thời điểm cấp token đầu tiên của một họ refresh token

Mỗi lần refresh tạo dòng mới cùng `family_id`, nên `created_at` của dòng mới nhất không cho
biết họ token đã sống bao lâu. Cột này giữ mốc đó để kẹp tổng thời gian sống theo chính sách
`session_max_hours` của công ty (connector/oauth_store.py). Dòng cũ lấy `created_at` nhỏ nhất
trong họ.

Revision ID: 0030_mcp_token_family_start
Revises: 0029_mcp_oauth
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_mcp_token_family_start"
down_revision: str | None = "0029_mcp_oauth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mcp_tokens",
                  sa.Column("family_created_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE mcp_tokens AS t SET family_created_at = f.started "
               "FROM (SELECT family_id, min(created_at) AS started FROM mcp_tokens "
               "GROUP BY family_id) AS f WHERE f.family_id = t.family_id")
    op.alter_column("mcp_tokens", "family_created_at", nullable=False,
                    server_default=sa.text("now()"))


def downgrade() -> None:
    op.drop_column("mcp_tokens", "family_created_at")
