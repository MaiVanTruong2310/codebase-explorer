"""IP đăng nhập

- `sessions.login_ip`, `sessions.last_ip`: IP lúc đăng nhập và IP gần nhất của phiên.
- `sessions.ip_noted*`: lần cuối ghi `login_ips` của phiên, để giới hạn tần suất ghi.
- `users.show_login_ips`: tài khoản cá nhân chọn hiện IP đầy đủ (mặc định ẩn).
- `login_ips`: IP mỗi phiên đã dùng trong workspace công ty (Teams/Enterprise), để admin
  workspace đó xem theo từng người.
- Bật RLS cho bảng mới như các bảng khác: chỉ backend đọc ghi được.

Thiết kế: docs/design/login-ips.md.

Revision ID: 0016_login_ips
Revises: 0015_user_mfa
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_login_ips"
down_revision: str | None = "0015_user_mfa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("login_ip", sa.String(45)))
    op.add_column("sessions", sa.Column("last_ip", sa.String(45)))
    op.add_column("sessions", sa.Column("ip_noted", sa.String(45)))
    op.add_column("sessions", sa.Column("ip_noted_tenant_id", sa.Uuid()))
    op.add_column("sessions", sa.Column("ip_noted_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("show_login_ips", sa.Boolean(), nullable=False,
                                     server_default=sa.text("false")))
    op.create_table(
        "login_ips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("ip", sa.String(45), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "session_id", "ip", name="uq_login_ips_session_ip"),
    )
    op.create_index("ix_login_ips_tenant_user", "login_ips",
                    ["tenant_id", "user_id", "last_seen_at"])
    op.create_index("ix_login_ips_last_seen", "login_ips", ["last_seen_at"])
    op.execute("ALTER TABLE login_ips ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_login_ips_last_seen", "login_ips")
    op.drop_index("ix_login_ips_tenant_user", "login_ips")
    op.drop_table("login_ips")
    op.drop_column("users", "show_login_ips")
    op.drop_column("sessions", "ip_noted_at")
    op.drop_column("sessions", "ip_noted_tenant_id")
    op.drop_column("sessions", "ip_noted")
    op.drop_column("sessions", "last_ip")
    op.drop_column("sessions", "login_ip")
