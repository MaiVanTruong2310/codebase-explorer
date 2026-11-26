"""Bỏ nhánh đi ngược OVERRIDES khi thống kê của repo cho biết không có cạnh này."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from explorer.store.queries._walk import _has_edges
from explorer.tenancy import RepoScope


def _scope(stats: dict[str, Any] | None) -> RepoScope:
    return cast(RepoScope, SimpleNamespace(repo=SimpleNamespace(stats=stats)))


def test_skip_when_stats_show_no_edges() -> None:
    assert not _has_edges(_scope({"edges": {"CALLS": 10, "IMPORTS": 2}}), ["OVERRIDES"])
    assert not _has_edges(_scope({"edges": {"OVERRIDES": 0}}), ["OVERRIDES"])


def test_keep_when_edges_exist_or_stats_unknown() -> None:
    assert _has_edges(_scope({"edges": {"OVERRIDES": 3}}), ["OVERRIDES"])
    assert _has_edges(_scope(None), ["OVERRIDES"])
    assert _has_edges(_scope({"nodes": {}}), ["OVERRIDES"])
