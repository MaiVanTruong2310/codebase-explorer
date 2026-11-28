"""Thay đổi giữa hai lần quét: hash thân node, bảng scan_changes, tóm tắt trên repos

- `nodes.body_hash`: hash thân file/class/hàm/method (analysis/fingerprint.py, pipeline 6).
  Đồ thị cũ để NULL; lần quét lại đầu tiên chưa biết node nào đã sửa, chỉ biết thêm/xoá.
- `scan_changes`: node thêm, sửa, xoá so với lần quét thành công trước.
- `repos.changes_summary`: commit, pipeline và số đếm của lần so sánh gần nhất.
- Bật RLS cho bảng mới như các bảng khác.

Revision ID: 0014_scan_changes
Revises: 0013_platform_settings
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0014_scan_changes"
down_revision: str | None = "0013_platform_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("nodes", sa.Column("body_hash", sa.String(16)))
    op.add_column("repos", sa.Column("changes_summary", JSONB()))
    op.create_table(
        "scan_changes",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("repo_id", sa.Uuid(), primary_key=True),
        sa.Column("node_id", sa.Text(), primary_key=True),
        sa.Column("change", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer()),
        sa.ForeignKeyConstraint(["tenant_id", "repo_id"], ["repos.tenant_id", "repos.id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("change IN ('added', 'modified', 'removed')",
                           name="ck_scan_changes_change"),
    )
    op.execute("ALTER TABLE scan_changes ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("scan_changes")
    op.drop_column("repos", "changes_summary")
    op.drop_column("nodes", "body_hash")
