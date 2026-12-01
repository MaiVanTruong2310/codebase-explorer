"""Nhận diện điểm vào Alembic (analysis/entry_points.py)."""

from __future__ import annotations

import pytest

from explorer.analysis.entry_points import (
    ALEMBIC_MIGRATION,
    entry_decorator_for,
    is_alembic_migration,
)


@pytest.mark.parametrize("path,name,expected", [
    ("backend/migrations/versions/0001_x.py", "upgrade", True),
    ("backend/migrations/versions/0001_x.py", "downgrade", True),
    ("alembic/versions/abc123.py", "upgrade", True),
    ("migrations/versions/0009_memberships.py", "downgrade", True),
    # Khác thư mục: không coi là migration.
    ("backend/src/explorer/core/plans.py", "upgrade", False),
    # Cùng thư mục nhưng tên khác: không loại.
    ("backend/migrations/versions/0001_x.py", "revision", False),
    # Thư mục migrations nhưng không phải versions/: không loại.
    ("backend/migrations/env.py", "upgrade", False),
])
def test_is_alembic_migration(path: str, name: str, expected: bool) -> None:
    assert is_alembic_migration(path, name) is expected


def test_entry_decorator_marks_migration_functions() -> None:
    mig = "backend/migrations/versions/0001_x.py"
    assert entry_decorator_for(mig, [], "upgrade") == ALEMBIC_MIGRATION
    assert entry_decorator_for(mig, [], "downgrade") == ALEMBIC_MIGRATION
    # Không truyền tên thì giữ hành vi cũ (chỉ xét decorator).
    assert entry_decorator_for(mig, []) is None
    # Hàm thường trong file migration không bị coi là điểm vào.
    assert entry_decorator_for(mig, [], "helper") is None
    # `upgrade` ngoài thư mục migration không bị coi là điểm vào.
    assert entry_decorator_for("app/svc.py", [], "upgrade") is None
    # Decorator điểm vào Python vẫn hoạt động như cũ.
    assert entry_decorator_for("app/api.py", ["router.get"], "list_items") == "router.get"
