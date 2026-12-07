"""Phiên đăng nhập web lưu phía server.

Cookie chứa token gốc; bảng `sessions` chỉ lưu SHA-256 của token. Thu hồi phiên (đăng xuất,
đổi mật khẩu, admin vô hiệu hoá user) có hiệu lực ngay ở request kế tiếp.

Hạn phiên tính tuyệt đối từ lúc đăng nhập, không gia hạn theo hoạt động: tối đa
`session_ttl_days` (mặc định 3 ngày) khi chọn ghi nhớ, `session_short_ttl_hours` khi không.
Quá hạn phải đăng nhập lại, và tài khoản bật xác thực 2 lớp phải nhập mã lại. Giới hạn theo
`created_at` áp cả cho phiên tạo khi hạn còn dài hơn (trước đây 30 ngày). Workspace Enterprise
có thể đặt hạn ngắn hơn (auth/policy.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..store.models import (
    AuthSession,
    McpToken,
    Membership,
    MfaChallenge,
    OAuthCode,
    Tenant,
    TenantPolicy,
    User,
)
from .login_ips import normalize_ip, purge_expired
from .tokens import hash_token, new_token

COOKIE_NAME = "cbx_session"
# Ghi `last_seen_at` tối đa một lần mỗi khoảng này, để không ghi DB ở mọi request.
_TOUCH_EVERY = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class ActiveSession:
    """Phiên hợp lệ. `tenant` và `membership` là workspace đang chọn; None khi tài khoản chưa
    thuộc workspace nào đang hoạt động."""

    session: AuthSession
    user: User
    tenant: Tenant | None
    membership: Membership | None


def now() -> datetime:
    return datetime.now(UTC)


def _oldest_allowed(at: datetime) -> datetime:
    """Phiên tạo trước mốc này đã quá thời hạn tối đa, dù `expires_at` còn xa hơn."""
    return at - timedelta(days=get_settings().session_ttl_days)


def policy_max_hours(db: Session, user: User, tenant_id: uuid.UUID | None) -> int | None:
    """Thời gian tối đa của phiên theo chính sách công ty (`tenant_policies.session_max_hours`),
    ngắn nhất giữa công ty của tài khoản managed và workspace Enterprise `tenant_id` của phiên.
    None khi không công ty nào đặt."""
    ids = {i for i in (user.managed_tenant_id, tenant_id) if i is not None}
    if not ids:
        return None
    rows = db.execute(select(TenantPolicy.session_max_hours)
                      .join(Tenant, Tenant.id == TenantPolicy.tenant_id)
                      .where(TenantPolicy.tenant_id.in_(ids), Tenant.plan == "enterprise",
                             TenantPolicy.session_max_hours.is_not(None))).scalars().all()
    hours = [h for h in rows if h is not None]
    return min(hours) if hours else None


def create_session(db: Session, user: User, *, remember: bool, user_agent: str | None,
                   tenant_id: uuid.UUID | None = None,
                   mfa_verified: bool = False, ip: str | None = None) -> tuple[str, AuthSession]:
    """Tạo phiên mới (luôn mới sau khi đăng nhập, chống session fixation). `tenant_id`: workspace
    mở sẵn; bỏ trống thì vào workspace tham gia gần nhất (xem auth/workspaces.py).
    `mfa_verified`: phiên tạo sau khi đã nhập đúng mã xác thực 2 lớp (auth/mfa.py).
    `ip`: IP client như máy chủ thấy (auth/login_ips.py)."""
    from .workspaces import default_workspace  # tránh import vòng

    settings = get_settings()
    ttl = (timedelta(days=settings.session_ttl_days) if remember
           else timedelta(hours=settings.session_short_ttl_hours))
    raw, digest = new_token()
    t = now()
    addr = normalize_ip(ip)
    workspace = tenant_id or default_workspace(db, user.id)
    cap = policy_max_hours(db, user, workspace)
    if cap is not None:
        ttl = min(ttl, timedelta(hours=cap))
    row = AuthSession(tenant_id=workspace, user_id=user.id,
                      token_hash=digest, user_agent=(user_agent or "")[:300] or None,
                      expires_at=t + ttl, last_seen_at=t,
                      mfa_verified_at=t if mfa_verified else None,
                      login_ip=addr, last_ip=addr)
    db.add(row)
    user.last_login_at = t
    db.flush()
    purge_expired(db, t)
    return raw, row


def resolve_session(db: Session, raw: str, ip: str | None = None) -> ActiveSession | None:
    """Phiên còn hạn, chưa thu hồi, của user đang hoạt động; None nếu không có.

    Workspace của phiên không còn dùng được (bị gỡ, bị khoá, workspace bị xoá) thì phiên tự
    chuyển sang workspace khác của user; không còn workspace nào thì `tenant` là None.

    `ip`: IP của request, ghi vào `sessions.last_ip` khi đổi. Bảng `login_ips` (IP theo
    workspace công ty) do api/deps.py::get_principal ghi, không ghi ở đây."""
    from .workspaces import active_membership, default_workspace  # tránh import vòng

    t = now()
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == hash_token(raw), AuthSession.revoked_at.is_(None),
               AuthSession.expires_at > t, AuthSession.created_at > _oldest_allowed(t),
               User.is_active.is_(True))
    ).first()
    if row is None:
        return None
    sess, user = row
    changed = False
    current = active_membership(db, sess.tenant_id, user.id)
    if current is None:
        fallback = default_workspace(db, user.id)
        if fallback != sess.tenant_id:
            sess.tenant_id = fallback
            changed = True
        current = active_membership(db, fallback, user.id)
    # Hạn phiên theo chính sách công ty áp cho mọi API, kể cả API cấp tài khoản (/me, thông
    # báo, đổi mật khẩu), không chỉ API của workspace (auth/policy.py): công ty đặt 1 giờ thì
    # cookie 3 ngày không được dùng tiếp sau 1 giờ. Đổi workspace đang chọn sang workspace có
    # hạn ngắn hơn cũng làm phiên cũ hết hạn.
    cap = policy_max_hours(db, user, sess.tenant_id)
    if cap is not None and t - sess.created_at > timedelta(hours=cap):
        sess.revoked_at = t
        db.commit()
        return None
    addr = normalize_ip(ip)
    if addr is not None and addr != sess.last_ip:
        sess.last_ip = addr
        changed = True
    if t - sess.last_seen_at > _TOUCH_EVERY:
        sess.last_seen_at = t
        changed = True
    if changed:
        db.commit()
    return ActiveSession(sess, user, current.tenant if current else None,
                         current.membership if current else None)


def revoke_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> bool:
    """Thu hồi một phiên của chính user. Phiên của user khác coi như không tồn tại."""
    result = db.execute(update(AuthSession)
                        .where(AuthSession.id == session_id, AuthSession.user_id == user_id,
                               AuthSession.revoked_at.is_(None))
                        .values(revoked_at=now()))
    return bool(result.rowcount)  # type: ignore[attr-defined]


def revoke_by_token(db: Session, raw: str) -> None:
    db.execute(update(AuthSession)
               .where(AuthSession.token_hash == hash_token(raw), AuthSession.revoked_at.is_(None))
               .values(revoked_at=now()))


def revoke_all(db: Session, user_id: uuid.UUID, *, keep: uuid.UUID | None = None) -> None:
    """Thu hồi mọi phiên (trừ `keep`) và huỷ các bước chờ MFA đang mở: bước chờ tạo trước lúc đổi
    hoặc đặt lại mật khẩu vẫn còn hạn vài phút và nếu giữ lại thì hoàn tất được
    `/auth/mfa/verify` để mở phiên mới. Thu hồi luôn token MCP và mã uỷ quyền chưa dùng: kẻ đã
    lấy được token (hoặc kịp tạo token bằng mật khẩu cũ / phiên chưa qua MFA) mất quyền ngay
    khi chủ tài khoản đổi mật khẩu, bật MFA hay bị cấp lại mật khẩu tạm."""
    db.execute(delete(MfaChallenge).where(MfaChallenge.user_id == user_id))
    stmt = (update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)))
    if keep is not None:
        stmt = stmt.where(AuthSession.id != keep)
    db.execute(stmt.values(revoked_at=now()))
    revoke_mcp_access(db, user_id)


def revoke_mcp_access(db: Session, user_id: uuid.UUID,
                      tenant_id: uuid.UUID | None = None) -> None:
    """Thu hồi token MCP (connector/) và vô hiệu mã uỷ quyền chưa dùng của một người, trong mọi
    workspace hoặc chỉ `tenant_id` (bị gỡ hay bị khoá khỏi một workspace)."""
    t = now()
    tokens = update(McpToken).where(McpToken.user_id == user_id, McpToken.revoked_at.is_(None))
    codes = update(OAuthCode).where(OAuthCode.user_id == user_id, OAuthCode.used_at.is_(None))
    if tenant_id is not None:
        tokens = tokens.where(McpToken.tenant_id == tenant_id)
        codes = codes.where(OAuthCode.tenant_id == tenant_id)
    db.execute(tokens.values(revoked_at=t))
    db.execute(codes.values(used_at=t))


def list_sessions(db: Session, user_id: uuid.UUID) -> list[AuthSession]:
    t = now()
    return list(db.scalars(select(AuthSession)
                           .where(AuthSession.user_id == user_id,
                                  AuthSession.revoked_at.is_(None),
                                  AuthSession.expires_at > t,
                                  AuthSession.created_at > _oldest_allowed(t))
                           .order_by(AuthSession.last_seen_at.desc())))
