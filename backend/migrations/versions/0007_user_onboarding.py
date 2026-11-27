"""users: thời điểm đồng ý điều khoản và bước hoàn tất hồ sơ sau đăng nhập GitHub/Google

Tài khoản đã có trước migration này giữ `onboarding = NULL` (không bị bắt làm lại) và
`terms_accepted_at = NULL` (không có bằng chứng đã đồng ý, nên không tự điền).

Revision ID: 0007_user_onboarding
Revises: 0006_auth
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_user_onboarding"
down_revision: str | None = "0006_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("terms_accepted_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("onboarding", sa.String(16)))
    op.create_check_constraint("ck_users_onboarding", "users",
                               "onboarding IS NULL OR onboarding IN ('workspace', 'profile')")


def downgrade() -> None:
    op.drop_constraint("ck_users_onboarding", "users", type_="check")
    op.drop_column("users", "onboarding")
    op.drop_column("users", "terms_accepted_at")
