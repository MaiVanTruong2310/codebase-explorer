"""Phiên đăng nhập khu Operator trên web (bảng ops_sessions)

Đăng nhập Operator chuyển từ kiểm tra phía trình duyệt sang backend: tên đăng nhập, mật khẩu
và mã TOTP (ops/operator_auth.py). Bảng này giữ phiên sau khi đăng nhập; DB chỉ lưu SHA-256
của token. Bước thời gian của mã TOTP gần nhất nằm ở `platform_settings` (key `ops_totp`),
không cần bảng riêng.

Bật RLS như các bảng khác: chỉ backend đọc ghi được.

Revision ID: 0019_ops_sessions
Revises: 0018_github_installations
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_ops_sessions"
down_revision: str | None = "0018_github_installations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ops_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("login", sa.String(200), nullable=False),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.execute("ALTER TABLE ops_sessions ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("ops_sessions")
