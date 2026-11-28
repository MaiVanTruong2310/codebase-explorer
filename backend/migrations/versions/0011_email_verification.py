"""Xác minh email và đặt lại mật khẩu qua email

- `users.email_verified_at`: thời điểm chứng minh được quyền sở hữu email. Tài khoản đã liên
  kết GitHub/Google được coi là đã xác minh từ lúc tạo (nhà cung cấp chỉ trả email đã xác
  minh); tài khoản chỉ có mật khẩu để NULL và phải xác minh.
- Bảng `email_tokens` cho link xác minh / đặt lại mật khẩu (lưu SHA-256, dùng một lần).
- Bật RLS cho bảng mới (0010 chỉ bật cho bảng có sẵn lúc nó chạy; quyền mặc định của
  anon/authenticated trên Supabase đã bị thu ở 0010).

Revision ID: 0011_email_verification
Revises: 0010_lock_public_roles
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_email_verification"
down_revision: str | None = "0010_lock_public_roles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE users u SET email_verified_at = u.created_at
        WHERE EXISTS (SELECT 1 FROM user_identities i WHERE i.user_id = u.id)
    """)
    op.create_table(
        "email_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("purpose IN ('verify_email', 'reset_password')",
                           name="ck_email_tokens_purpose"),
    )
    op.create_index("ix_email_tokens_user", "email_tokens", ["user_id", "purpose"])
    op.execute("ALTER TABLE email_tokens ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_email_tokens_user", "email_tokens")
    op.drop_table("email_tokens")
    op.drop_column("users", "email_verified_at")
