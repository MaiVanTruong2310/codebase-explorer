"""Teams theo kiểu Google Family: chỉ còn chủ nhà và thành viên, không ghi IP đăng nhập

Gói Teams là nhóm hợp tác giữa các tài khoản cá nhân (docs/design/enterprise-plan.md). Migration:

- Chuyển vai trò `admin` / `read_only` của thành viên và lời mời đang chờ trong workspace Teams
  về `developer` (hiển thị là "Thành viên"). Các thành viên này mất quyền quản trị / quyền
  chỉ-xem tương ứng; cần báo trước cho người dùng Teams khi triển khai.
- Xoá IP đã ghi trong `login_ips` của workspace Teams (không còn ai xem được, không giữ nữa).

Không đảo ngược được: downgrade không khôi phục vai trò và IP đã xoá.

Revision ID: 0020_teams_family
Revises: 0019_ops_sessions
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0020_teams_family"
down_revision: str | None = "0019_ops_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEAMS = "(SELECT id FROM tenants WHERE plan = 'teams')"


def upgrade() -> None:
    op.execute(f"""
        UPDATE memberships SET role = 'developer'
        WHERE role IN ('admin', 'read_only') AND tenant_id IN {_TEAMS}
    """)
    op.execute(f"""
        UPDATE invites SET role = 'developer'
        WHERE role IN ('admin', 'read_only') AND accepted_at IS NULL AND revoked_at IS NULL
          AND tenant_id IN {_TEAMS}
    """)
    op.execute(f"DELETE FROM login_ips WHERE tenant_id IN {_TEAMS}")


def downgrade() -> None:
    # Dữ liệu cũ (vai trò, IP) đã mất; không có gì để khôi phục.
    pass
