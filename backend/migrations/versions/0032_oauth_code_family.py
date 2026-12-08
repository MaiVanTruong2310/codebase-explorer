"""oauth_codes.family_id: họ token đã cấp từ mã uỷ quyền

Mã uỷ quyền bị dùng lại lần hai là dấu hiệu mã đã lộ. RFC 6749 mục 4.1.2 khuyên thu hồi các
token đã cấp từ mã đó, nên khi đổi mã thành công ta ghi lại `family_id` của họ token vừa cấp
(connector/oauth_store.py `exchange_code`). Mã cũ (trước migration) để NULL.

Revision ID: 0032_oauth_code_family
Revises: 0031_mfa_pending_secret
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_oauth_code_family"
down_revision: str | None = "0031_mfa_pending_secret"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("oauth_codes", sa.Column("family_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("oauth_codes", "family_id")
