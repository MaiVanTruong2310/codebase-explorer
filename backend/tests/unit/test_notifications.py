"""Luật sinh thông báo (notifications/service.py), không cần DB."""

from __future__ import annotations

import re
from pathlib import Path

from explorer.auth.audit import AUDIT_ACTIONS
from explorer.notifications.service import (
    NOTIFICATION_KINDS,
    RULES,
    pick_params,
    rule_for,
)

FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src"


def test_every_kind_has_a_rule_and_is_an_audit_action() -> None:
    assert set(RULES) == set(NOTIFICATION_KINDS)
    assert set(NOTIFICATION_KINDS) <= set(AUDIT_ACTIONS)


def test_only_account_security_notifies_the_actor() -> None:
    self_kinds = {k for k, r in RULES.items() if r.allow_self}
    assert self_kinds == {k for k in NOTIFICATION_KINDS if k.startswith("account.")}


def test_unknown_action_has_no_rule() -> None:
    assert rule_for("repo.added") is None
    assert rule_for("không-có") is None


def test_pick_params_keeps_only_listed_non_null_keys() -> None:
    details = {"from": "developer", "to": "admin", "ip": "1.2.3.4", "note": None}
    assert pick_params(details, ("from", "to", "note")) == {"from": "developer", "to": "admin"}


def test_recipient_rules() -> None:
    assert RULES["member.role_changed"].recipients == "target"
    assert RULES["invite.accepted"].recipients == "inviter"
    assert RULES["workspace.plan_expired"].recipients == "managers"
    # Không chép IP hay token sang thông báo.
    for rule in RULES.values():
        assert not {"ip", "token", "password", "temp_password"} & set(rule.keep)


def test_frontend_kinds_match_backend() -> None:
    """`NotificationKind` ở remoteAuth.ts phải khớp backend để frontend dựng được câu."""
    src = (FRONTEND / "features" / "auth" / "remoteAuth.ts").read_text(encoding="utf-8")
    block = src.split("export type NotificationKind =", 1)[1].split(";", 1)[0]
    assert set(re.findall(r'"([a-z_.]+)"', block)) == set(NOTIFICATION_KINDS)
    text = (FRONTEND / "features" / "notifications" / "notificationText.ts").read_text(
        encoding="utf-8")
    for kind in NOTIFICATION_KINDS:
        assert f'case "{kind}"' in text, kind
