"""Xác thực 2 lớp bằng ứng dụng Authenticator (TOTP)

- `user_mfa`: secret TOTP đã mã hoá AES-GCM của từng tài khoản, trạng thái bật/đang thiết lập
  và bước thời gian của mã gần nhất (chống dùng lại mã).
- `mfa_recovery_codes`: mã khôi phục dùng một lần, chỉ lưu SHA-256.
- `mfa_challenges`: đăng nhập đã qua bước 1 (mật khẩu, GitHub, Google), đang chờ mã.
- `sessions.mfa_verified_at`: phiên đã qua bước xác thực 2 lớp lúc nào.
- Bật RLS cho bảng mới như các bảng khác: chỉ backend đọc ghi được.

Thiết kế: docs/design/mfa-totp-plan.md.

Revision ID: 0015_user_mfa
Revises: 0014_scan_changes
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_user_mfa"
down_revision: str | None = "0014_scan_changes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("mfa_verified_at", sa.DateTime(timezone=True)))
    op.create_table(
        "user_mfa",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("secret_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("secret_nonce", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True)),
        sa.Column("setup_expires_at", sa.DateTime(timezone=True)),
        sa.Column("last_used_step", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", "code_hash", name="uq_mfa_recovery_codes_user_hash"),
    )
    op.create_table(
        "mfa_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="SET NULL")),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("remember", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("method IN ('password', 'github', 'google')",
                           name="ck_mfa_challenges_method"),
    )
    op.create_index("ix_mfa_challenges_user", "mfa_challenges", ["user_id"])
    for table in ("user_mfa", "mfa_recovery_codes", "mfa_challenges"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_mfa_challenges_user", "mfa_challenges")
    op.drop_table("mfa_challenges")
    op.drop_table("mfa_recovery_codes")
    op.drop_table("user_mfa")
    op.drop_column("sessions", "mfa_verified_at")
