"""user_mfa.pending_*: secret mới đang chờ xác nhận khi đổi thiết bị xác thực 2 lớp

Đổi thiết bị (auth/mfa.py `start_device_change`) không tắt MFA: secret cũ vẫn dùng được cho
tới khi mã đầu tiên từ thiết bị mới đúng, lúc đó secret mới mới thay secret cũ. Bỏ dở giữa
chừng thì tài khoản vẫn ở trạng thái cũ, không bị khoá và không mất MFA.

Revision ID: 0031_mfa_pending_secret
Revises: 0030_mcp_token_family_start
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_mfa_pending_secret"
down_revision: str | None = "0030_mcp_token_family_start"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_mfa", sa.Column("pending_ciphertext", sa.LargeBinary(), nullable=True))
    op.add_column("user_mfa", sa.Column("pending_nonce", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_mfa", "pending_nonce")
    op.drop_column("user_mfa", "pending_ciphertext")
