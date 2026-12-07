"""Mỗi repo GitHub chỉ được thêm một lần trong một workspace

`add_github_repo` kiểm trùng bằng SELECT rồi mới INSERT, nên hai request đồng thời cùng thêm một
repo đều qua được. Index unique một phần `(tenant_id, github_repo_id)` chặn ở tầng DB.

Nếu dữ liệu cũ đã có bản trùng, migration dừng với thông báo rõ thay vì xoá dữ liệu: gỡ bản thừa
rồi chạy lại.

Revision ID: 0027_repo_github_unique
Revises: 0026_scan_claim
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_repo_github_unique"
down_revision: str | None = "0026_scan_claim"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_context().as_sql:
        # Chế độ offline (`alembic upgrade --sql`): không có kết nối để kiểm bản trùng; nếu có
        # trùng thì lệnh CREATE UNIQUE INDEX trong script tự báo lỗi khi chạy.
        _create_index()
        return
    dup = op.get_bind().execute(sa.text(
        "SELECT tenant_id, github_repo_id FROM repos WHERE github_repo_id IS NOT NULL "
        "GROUP BY tenant_id, github_repo_id HAVING count(*) > 1 LIMIT 1")).first()
    if dup is not None:
        raise RuntimeError(
            f"repos có bản trùng (tenant {dup[0]}, github_repo_id {dup[1]}): xoá bản thừa "
            "trước khi chạy migration này")
    _create_index()


def _create_index() -> None:
    op.create_index("ux_repos_tenant_github_repo", "repos", ["tenant_id", "github_repo_id"],
                    unique=True, postgresql_where=sa.text("github_repo_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ux_repos_tenant_github_repo", table_name="repos")
