"""repos: nguồn GitHub (source_url, source_ref), source_path cho phép NULL

Repo quét từ GitHub không có thư mục cố định trên máy chạy backend: mỗi lần quét tải
tarball vào thư mục tạm rồi xoá. Code xem lại được đọc từ GitHub theo `commit_sha`.

Revision ID: 0008_repo_github_source
Revises: 0007_user_onboarding
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_repo_github_source"
down_revision: str | None = "0007_user_onboarding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("repos", sa.Column("source_url", sa.Text(), nullable=True))
    op.add_column("repos", sa.Column("source_ref", sa.Text(), nullable=True))
    op.alter_column("repos", "source_path", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    # Repo GitHub không có thư mục cục bộ; đặt chuỗi rỗng để khôi phục NOT NULL.
    op.execute("UPDATE repos SET source_path = '' WHERE source_path IS NULL")
    op.alter_column("repos", "source_path", existing_type=sa.Text(), nullable=False)
    op.drop_column("repos", "source_ref")
    op.drop_column("repos", "source_url")
