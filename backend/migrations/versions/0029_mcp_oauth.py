"""OAuth cho MCP connector (bảng oauth_clients, oauth_codes, mcp_tokens)

Thiết kế: docs/design/mcp-server.md. Client (Claude) tự đăng ký qua Dynamic Client
Registration; mã uỷ quyền và token gắn với một người trong một workspace. Mã và token chỉ lưu
SHA-256. Xoá tài khoản hoặc workspace thì xoá mã và token của nó.

Bật RLS như các bảng khác: chỉ backend đọc ghi được.

Revision ID: 0029_mcp_oauth
Revises: 0028_notifications
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0029_mcp_oauth"
down_revision: str | None = "0028_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "oauth_clients",
        sa.Column("client_id", sa.String(64), primary_key=True),
        sa.Column("client_name", sa.String(200)),
        sa.Column("redirect_uris", ARRAY(sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_NOW),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "oauth_codes",
        sa.Column("code_hash", sa.LargeBinary(), primary_key=True),
        sa.Column("client_id", sa.String(64),
                  sa.ForeignKey("oauth_clients.client_id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.String(128), nullable=False),
        sa.Column("resource", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_NOW),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "mcp_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.String(64),
                  sa.ForeignKey("oauth_clients.client_id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("access_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("refresh_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_NOW),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mcp_tokens_family", "mcp_tokens", ["family_id"])
    op.create_index("ix_mcp_tokens_user", "mcp_tokens", ["user_id", "tenant_id"])
    for table in ("oauth_clients", "oauth_codes", "mcp_tokens"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_mcp_tokens_user", "mcp_tokens")
    op.drop_index("ix_mcp_tokens_family", "mcp_tokens")
    op.drop_table("mcp_tokens")
    op.drop_table("oauth_codes")
    op.drop_table("oauth_clients")
