"""GitHub App: các lần cài App gắn với workspace, và repo đọc qua App (kể cả private)

- `github_installations`: installation đã xác minh thuộc tài khoản GitHub của người gắn.
  Không lưu token.
- `repos.github_installation_id`, `repos.github_repo_id`: repo quét bằng token của
  installation. Không có khoá ngoại tới `github_installations` vì gỡ App không được xoá đồ thị
  đã quét; repo chỉ không quét lại được nữa.
- Bật RLS cho bảng mới như các bảng khác: chỉ backend đọc ghi được.

Thiết kế: docs/design/github-private-repos-plan.md.

Revision ID: 0018_github_installations
Revises: 0017_plan_requests
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_github_installations"
down_revision: str | None = "0017_plan_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "github_installations",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("installation_id", sa.BigInteger(), primary_key=True),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("account_login", sa.String(100), nullable=False),
        sa.Column("account_type", sa.String(20), nullable=False),
        sa.Column("linked_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("suspended_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_github_installations_installation", "github_installations",
                    ["installation_id"])
    op.execute("ALTER TABLE github_installations ENABLE ROW LEVEL SECURITY")
    op.add_column("repos", sa.Column("github_installation_id", sa.BigInteger()))
    op.add_column("repos", sa.Column("github_repo_id", sa.BigInteger()))


def downgrade() -> None:
    op.drop_column("repos", "github_repo_id")
    op.drop_column("repos", "github_installation_id")
    op.drop_index("ix_github_installations_installation", "github_installations")
    op.drop_table("github_installations")
