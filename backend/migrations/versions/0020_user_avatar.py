"""Ảnh đại diện của tài khoản (cột avatar_* trên users)

Ảnh nhỏ (đã giới hạn dung lượng ở api/routers/me.py) lưu thẳng trong DB, chưa cần kho object.
`avatar_updated_at` dùng làm số phiên bản trong URL để trình duyệt tải lại khi đổi ảnh.

Revision ID: 0020_user_avatar
Revises: 0019_ops_sessions
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_user_avatar"
down_revision: str | None = "0019_ops_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("avatar_data", sa.LargeBinary()))
    op.add_column("users", sa.Column("avatar_type", sa.String(32)))
    op.add_column("users", sa.Column("avatar_updated_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("users", "avatar_updated_at")
    op.drop_column("users", "avatar_type")
    op.drop_column("users", "avatar_data")
