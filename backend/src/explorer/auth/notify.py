"""Thư báo cho người bị tác động bởi thao tác của người khác hoặc thay đổi nhạy cảm trên tài
khoản: bị đổi vai trò, bị tạm khoá, bị gỡ khỏi workspace, mật khẩu bị đổi.

Gọi SAU khi commit: thao tác đã chắc chắn xảy ra mới báo. Gửi hỏng chỉ trả False (xem
mail/sender.py), không làm hỏng thao tác chính. Link trong thư không chứa token, chỉ trỏ
vào trang của ứng dụng.

Không báo khi người dùng tự làm với chính mình (tự rời workspace), và không báo cho tài
khoản đã bị khoá toàn bộ (`users.is_active = False`).
"""

from __future__ import annotations

from ..core.config import get_settings
from ..mail import Mailer, templates
from ..store.models import Tenant, User


def _url(path: str) -> str:
    return f"{get_settings().app_base_url.rstrip('/')}{path}"


def _label(user: User) -> str:
    return user.name or user.email


def _skip(target: User, actor: User | None) -> bool:
    return not target.is_active or (actor is not None and actor.id == target.id)


def role_changed(mailer: Mailer, target: User, tenant: Tenant, old_role: str, new_role: str,
                 actor: User) -> bool:
    if _skip(target, actor) or old_role == new_role:
        return False
    return mailer.send(templates.role_changed(target.email, tenant.name, old_role, new_role,
                                              _label(actor), _url("/console")))


def deactivated(mailer: Mailer, target: User, tenant: Tenant, actor: User) -> bool:
    if _skip(target, actor):
        return False
    return mailer.send(templates.member_deactivated(target.email, tenant.name, _label(actor),
                                                    _url("/console")))


def removed(mailer: Mailer, target: User, tenant: Tenant, actor: User) -> bool:
    if _skip(target, actor):
        return False
    return mailer.send(templates.member_removed(target.email, tenant.name, _label(actor),
                                                _url("/console")))


def password_changed(mailer: Mailer, user: User, *, via_reset: bool) -> bool:
    if not user.is_active:
        return False
    return mailer.send(templates.password_changed(user.email, user.name, via_reset,
                                                  _url("/forgot-password")))


# Trang bảo mật của tài khoản trong console (tab Bảo mật & MFA).
SECURITY_PATH = "/console/settings?tab=security"


def mfa_changed(mailer: Mailer, user: User, *, enabled: bool) -> bool:
    if not user.is_active:
        return False
    return mailer.send(templates.mfa_changed(user.email, user.name, enabled,
                                             _url(SECURITY_PATH)))


def mfa_recovery_used(mailer: Mailer, user: User, *, left: int) -> bool:
    if not user.is_active:
        return False
    return mailer.send(templates.mfa_recovery_used(user.email, user.name, left,
                                                   _url(SECURITY_PATH)))
