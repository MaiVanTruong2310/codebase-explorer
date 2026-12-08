"""Bảng hạn mức theo gói (core.plans)."""

from __future__ import annotations

import pytest

from explorer.analysis.discover.limits import DEFAULT_MAX_FILES
from explorer.billing.contracts import teams_seat_limit
from explorer.core.errors import PlanLimitError
from explorer.core.plans import (
    ADVANCED_FEATURES,
    DEFAULT_PLAN,
    PLAN_IDS,
    PLANS,
    TEAMS_MAX_SEATS,
    TECH_MAX_DEPTH,
    TECH_MAX_FILES,
    check_can_suspend,
    check_depth,
    check_member_role,
    check_new_member,
    check_new_repo,
    check_seats_fit,
    limits_of,
    require_feature,
    require_mcp,
    require_repo_access,
)
from explorer.store.queries import MAX_DEPTH


def test_teams_seat_limit_uses_paid_seats() -> None:
    assert teams_seat_limit(25) == 25
    assert teams_seat_limit(1) == 2  # tối thiểu TEAMS_MIN_SEATS
    assert teams_seat_limit(10_000) == TEAMS_MAX_SEATS
    # Workspace Teams cũ chưa có số seat đã trả: giữ mức trần như trước.
    assert teams_seat_limit(None) == TEAMS_MAX_SEATS


def test_tech_limits_match_backend_constants() -> None:
    assert TECH_MAX_FILES == DEFAULT_MAX_FILES
    assert TECH_MAX_DEPTH == MAX_DEPTH
    for limits in PLANS.values():
        assert limits.max_files <= DEFAULT_MAX_FILES and limits.max_depth <= MAX_DEPTH


def test_every_plan_is_defined_and_default_is_starter() -> None:
    assert set(PLANS) == set(PLAN_IDS)
    assert DEFAULT_PLAN == "starter"


def test_unknown_plan_falls_back_to_least_privileged() -> None:
    assert limits_of("gold") is PLANS["starter"]
    assert limits_of("pro") is PLANS["pro"]


def test_starter_matches_pricing_page() -> None:
    starter = PLANS["starter"]
    assert (starter.max_repos, starter.max_files, starter.max_depth) == (1, 500, 3)
    assert starter.features == frozenset()
    pro = PLANS["pro"]
    assert (pro.max_repos, pro.max_files, pro.max_depth) == (10, 20_000, 10)
    assert pro.features == ADVANCED_FEATURES
    assert PLANS["teams"].max_repos is None and PLANS["enterprise"].max_repos is None


def test_starter_blocks_advanced_features_and_deep_graph() -> None:
    starter = PLANS["starter"]
    for feature in ADVANCED_FEATURES:
        with pytest.raises(PlanLimitError) as err:
            require_feature(starter, feature)
        assert err.value.plan == "starter"
    check_depth(starter, 3)
    with pytest.raises(PlanLimitError, match="độ sâu 3"):
        check_depth(starter, 4)


def test_repo_count_limit() -> None:
    check_new_repo(PLANS["starter"], 0)
    with pytest.raises(PlanLimitError, match="tối đa 1 repo"):
        check_new_repo(PLANS["starter"], 1)
    check_new_repo(PLANS["pro"], 9)
    with pytest.raises(PlanLimitError):
        check_new_repo(PLANS["pro"], 10)
    check_new_repo(PLANS["teams"], 10_000)


def test_paid_plans_allow_everything() -> None:
    for plan in ("pro", "teams", "enterprise"):
        limits = PLANS[plan]  # type: ignore[index]
        for feature in ADVANCED_FEATURES:
            require_feature(limits, feature)
        check_depth(limits, MAX_DEPTH)


def test_seat_limits_match_pricing() -> None:
    """Khớp bảng giá: Starter/Pro 1 người, Teams tối đa 500 seat, Enterprise không giới hạn."""
    assert PLANS["starter"].max_members == 1 and PLANS["pro"].max_members == 1
    assert PLANS["teams"].max_members == TEAMS_MAX_SEATS == 500
    assert PLANS["enterprise"].max_members is None
    with pytest.raises(PlanLimitError) as exc:
        check_new_member(PLANS["starter"], 1)
    assert exc.value.plan == "starter"
    check_new_member(PLANS["teams"], 499)
    with pytest.raises(PlanLimitError):
        check_new_member(PLANS["teams"], 500)
    check_new_member(PLANS["enterprise"], 10_000)


def test_teams_is_owner_and_member_only() -> None:
    """Teams kiểu Google Family: không admin, không read_only, không khoá thành viên."""
    check_member_role(PLANS["teams"], "owner")
    check_member_role(PLANS["teams"], "developer")
    for role in ("admin", "read_only"):
        with pytest.raises(PlanLimitError):
            check_member_role(PLANS["teams"], role)
        check_member_role(PLANS["enterprise"], role)
    with pytest.raises(PlanLimitError):
        check_can_suspend(PLANS["teams"])
    check_can_suspend(PLANS["enterprise"])


@pytest.mark.parametrize("plan", ["starter", "pro"])
def test_lower_plans_do_not_unlock_enterprise_roles(plan: str) -> None:
    """Workspace hạ từ Teams/Enterprise còn thành viên cũ: Starter/Pro không mở admin,
    read_only hay khoá thành viên (trước đây kế thừa mặc định 'mọi vai trò')."""
    limits = limits_of(plan)
    check_member_role(limits, "developer")
    for role in ("admin", "read_only"):
        with pytest.raises(PlanLimitError):
            check_member_role(limits, role)
    with pytest.raises(PlanLimitError):
        check_can_suspend(limits)


def test_mcp_and_repo_access_flags_follow_plan() -> None:
    """MCP từ Pro trở lên; phân quyền theo repo từ Teams trở lên."""
    assert [PLANS[p].mcp_enabled for p in PLAN_IDS] == [False, True, True, True]
    assert [PLANS[p].repo_access for p in PLAN_IDS] == [False, False, True, True]
    with pytest.raises(PlanLimitError):
        require_mcp(PLANS["starter"])
    require_mcp(PLANS["pro"])
    for plan in ("starter", "pro"):
        with pytest.raises(PlanLimitError):
            require_repo_access(limits_of(plan))
    require_repo_access(PLANS["teams"])


def test_downgrade_needs_seats_to_fit() -> None:
    """Hạ Teams nhiều người xuống Pro một người bị chặn; đủ chỗ thì được."""
    check_seats_fit(PLANS["pro"], 1)
    with pytest.raises(PlanLimitError):
        check_seats_fit(PLANS["pro"], 2)
    check_seats_fit(PLANS["teams"], TEAMS_MAX_SEATS)
