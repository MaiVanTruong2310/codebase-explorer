"""Xác thực 2 lớp bằng ứng dụng Authenticator: bật, tắt, mã khôi phục (`/api/me/mfa/*`) và
bước nhập mã khi đăng nhập (`/api/auth/mfa/verify`). Logic nằm ở auth/mfa.py; thiết kế ở
docs/design/mfa-totp-plan.md.

Mọi lần nhập sai mã hay mật khẩu ở đây được đếm vào `LoginLimiter` với khoá `mfa:<user_id>`,
nên không dò được mã bằng cách mở nhiều bước chờ hay gọi nhiều endpoint.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status

from ...auth import mfa, notify
from ...auth.audit import record
from ...auth.passwords import verify_password
from ...auth.policy import company_requires_mfa
from ...auth.sessions import now, revoke_all
from ...core.config import get_settings
from ...store.models import AuthSession, User
from ..auth_schemas import (
    MeOut,
    MfaCodeIn,
    MfaDisableIn,
    MfaSetupIn,
    MfaSetupOut,
    MfaStatusOut,
    MfaVerifyIn,
    RecoveryCodesOut,
)
from ..deps import AccountDep, LimiterDep, MailerDep, SessionDep, client_ip

router = APIRouter(tags=["mfa"])

# Tài khoản chỉ đăng nhập bằng GitHub/Google không có mật khẩu để nhập lại; thay vào đó phiên
# phải vừa đăng nhập trong khoảng này mới được bật MFA.
REAUTH_WINDOW = timedelta(minutes=10)


def _limit_key(user: User) -> str:
    return f"mfa:{user.id}"


def _too_many() -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                         "nhập sai quá nhiều lần, thử lại sau ít phút")


def _require_session(session: AuthSession | None) -> AuthSession:
    if session is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "tài khoản test không dùng được xác thực 2 lớp")
    return session


def _check_password(user: User, password: str | None, limiter: LimiterDep) -> None:
    """Tài khoản có mật khẩu phải nhập lại mật khẩu cho thao tác nhạy cảm."""
    if user.password_hash is None:
        return
    if not password or not verify_password(user.password_hash, password):
        limiter.fail(_limit_key(user))
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mật khẩu không đúng")


def _invalid_code(limiter: LimiterDep, user: User) -> HTTPException:
    limiter.fail(_limit_key(user))
    return HTTPException(status.HTTP_400_BAD_REQUEST, "mã xác thực không đúng")


@router.get("/me/mfa")
def mfa_status(session: SessionDep, account: AccountDep) -> MfaStatusOut:
    st = mfa.status_of(session, account.user.id)
    return MfaStatusOut(enabled=st.enabled, enabled_at=st.enabled_at,
                        recovery_codes_left=st.recovery_codes_left,
                        available=mfa.is_available())


@router.post("/me/mfa/setup")
def mfa_setup(body: MfaSetupIn, session: SessionDep, account: AccountDep,
              limiter: LimiterDep) -> MfaSetupOut:
    """Bắt đầu thiết lập: trả secret, URI và ảnh QR để thêm vào ứng dụng Authenticator. MFA
    chỉ bật sau khi gọi `/me/mfa/enable` với mã đúng (trong 10 phút)."""
    current = _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    if user.password_hash is not None:
        _check_password(user, body.password, limiter)
    elif now() - current.created_at > REAUTH_WINDOW:
        # Mã ổn định: giao diện mời đăng nhập lại bằng GitHub/Google rồi thử lại.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "reauth_required")
    info = mfa.start_setup(session, user)
    session.commit()
    return MfaSetupOut(secret=info.secret, otpauth_uri=info.otpauth_uri,
                       qr_svg=mfa.qr_data_uri(info.otpauth_uri), expires_at=info.expires_at)


@router.post("/me/mfa/enable")
def mfa_enable(body: MfaCodeIn, request: Request, session: SessionDep, account: AccountDep,
               limiter: LimiterDep, mailer: MailerDep) -> RecoveryCodesOut:
    """Xác nhận mã đầu tiên và bật MFA. Các phiên khác bị đăng xuất (có thể là phiên của kẻ
    đã biết mật khẩu); phiên hiện tại được coi là đã qua bước 2. Trả mã khôi phục một lần."""
    current = _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    try:
        codes = mfa.confirm_setup(session, user, body.code)
    except mfa.MfaError as exc:
        session.rollback()
        if exc.code == "mfa_invalid_code":
            raise _invalid_code(limiter, user) from exc
        raise
    current.mfa_verified_at = now()
    revoke_all(session, user.id, keep=current.id)
    # Tài khoản managed: sự kiện bảo mật tài khoản ghi vào nhật ký của công ty quản lý nó.
    record(session, "account.mfa_enabled", tenant_id=user.managed_tenant_id, actor_id=user.id,
           target_id=user.id, ip=client_ip(request))
    session.commit()
    limiter.reset(_limit_key(user))
    notify.mfa_changed(mailer, user, enabled=True)
    return RecoveryCodesOut(codes=codes)


@router.post("/me/mfa/disable", status_code=status.HTTP_204_NO_CONTENT)
def mfa_disable(body: MfaDisableIn, request: Request, session: SessionDep, account: AccountDep,
                limiter: LimiterDep, mailer: MailerDep) -> Response:
    """Tắt MFA: cần mã từ ứng dụng hoặc một mã khôi phục, kèm mật khẩu nếu tài khoản có."""
    _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    if not mfa.is_enabled(session, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "xác thực 2 lớp chưa bật")
    if company_requires_mfa(session, user):
        # Mã ổn định cho giao diện. Muốn đổi thiết bị thì dùng `/me/mfa/change` (mã cũ hoặc
        # mã khôi phục); mất cả hai thì nhờ admin công ty gỡ MFA.
        raise HTTPException(status.HTTP_409_CONFLICT, "mfa_required_by_company")
    _check_password(user, body.password, limiter)
    used = mfa.check_second_factor(session, user.id, code=body.code,
                                   recovery_code=body.recovery_code)
    if used is None:
        session.rollback()
        raise _invalid_code(limiter, user)
    mfa.disable(session, user.id)
    record(session, "account.mfa_disabled", tenant_id=user.managed_tenant_id, actor_id=user.id,
           target_id=user.id, details={"via": used}, ip=client_ip(request))
    session.commit()
    limiter.reset(_limit_key(user))
    notify.mfa_changed(mailer, user, enabled=False)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/mfa/change")
def mfa_change_start(body: MfaDisableIn, request: Request, session: SessionDep,
                     account: AccountDep, limiter: LimiterDep) -> MfaSetupOut:
    """Bắt đầu đổi thiết bị: cần mật khẩu (nếu có) và mã từ thiết bị cũ hoặc một mã khôi
    phục. Được cả khi công ty bắt buộc MFA, vì MFA vẫn bật suốt quá trình: secret cũ còn dùng
    được tới khi `/me/mfa/change/confirm` nhận đúng mã từ thiết bị mới."""
    _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    if not mfa.is_enabled(session, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "xác thực 2 lớp chưa bật")
    _check_password(user, body.password, limiter)
    used = mfa.check_second_factor(session, user.id, code=body.code,
                                   recovery_code=body.recovery_code)
    if used is None:
        session.rollback()
        raise _invalid_code(limiter, user)
    info = mfa.start_device_change(session, user)
    if used == "recovery":
        record(session, "account.mfa_recovery_used", tenant_id=user.managed_tenant_id,
               actor_id=user.id, target_id=user.id, ip=client_ip(request))
    session.commit()
    return MfaSetupOut(secret=info.secret, otpauth_uri=info.otpauth_uri,
                       qr_svg=mfa.qr_data_uri(info.otpauth_uri), expires_at=info.expires_at)


@router.post("/me/mfa/change/confirm")
def mfa_change_confirm(body: MfaCodeIn, request: Request, session: SessionDep,
                       account: AccountDep, limiter: LimiterDep,
                       mailer: MailerDep) -> RecoveryCodesOut:
    """Xác nhận mã đầu tiên từ thiết bị mới. Các phiên khác bị đăng xuất; trả bộ mã khôi
    phục mới (bộ cũ hết hiệu lực)."""
    current = _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    try:
        codes = mfa.confirm_device_change(session, user, body.code)
    except mfa.MfaError as exc:
        session.rollback()
        if exc.code == "mfa_invalid_code":
            raise _invalid_code(limiter, user) from exc
        raise
    current.mfa_verified_at = now()
    revoke_all(session, user.id, keep=current.id)
    record(session, "account.mfa_device_changed", tenant_id=user.managed_tenant_id,
           actor_id=user.id, target_id=user.id, ip=client_ip(request))
    session.commit()
    limiter.reset(_limit_key(user))
    notify.mfa_changed(mailer, user, enabled=True)
    return RecoveryCodesOut(codes=codes)


@router.post("/me/mfa/recovery-codes")
def mfa_regenerate(body: MfaCodeIn, request: Request, session: SessionDep,
                   account: AccountDep, limiter: LimiterDep) -> RecoveryCodesOut:
    """Sinh bộ mã khôi phục mới (bộ cũ hết hiệu lực). Cần mã từ ứng dụng Authenticator."""
    _require_session(account.session)
    user = account.user
    if limiter.blocked(_limit_key(user)):
        raise _too_many()
    if not mfa.is_enabled(session, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "xác thực 2 lớp chưa bật")
    if mfa.check_second_factor(session, user.id, code=body.code) is None:
        session.rollback()
        raise _invalid_code(limiter, user)
    codes = mfa.regenerate_recovery_codes(session, user.id)
    record(session, "account.mfa_recovery_regenerated", tenant_id=user.managed_tenant_id,
           actor_id=user.id, target_id=user.id, ip=client_ip(request))
    session.commit()
    return RecoveryCodesOut(codes=codes)


# --- Bước 2 khi đăng nhập ---

def set_challenge_cookie(response: Response, raw: str) -> None:
    response.set_cookie(mfa.MFA_COOKIE, raw, httponly=True, samesite="lax",
                        secure=get_settings().cookie_secure, path=mfa.MFA_COOKIE_PATH,
                        max_age=int(mfa.CHALLENGE_TTL.total_seconds()))


def _expired() -> HTTPException:
    # Mã ổn định: giao diện quay về bước nhập mật khẩu.
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "mfa_challenge_expired")


@router.post("/auth/mfa/verify")
def mfa_verify(body: MfaVerifyIn, request: Request, response: Response, session: SessionDep,
               limiter: LimiterDep, mailer: MailerDep) -> MeOut:
    """Nhập mã sau khi đã qua mật khẩu hoặc GitHub/Google. Đúng thì tạo phiên (như đăng nhập
    thường) và xoá cookie bước chờ. Sai 5 lần thì bước chờ bị huỷ, phải đăng nhập lại."""
    # Import trong hàm để tránh import vòng (auth.py dùng set_challenge_cookie).
    from .auth import _start_session as start_session

    raw = request.cookies.get(mfa.MFA_COOKIE)
    challenge = mfa.find_challenge(session, raw) if raw else None
    if challenge is None:
        raise _expired()
    user = session.get(User, challenge.user_id)
    if user is None or not user.is_active:
        session.rollback()
        raise _expired()
    if limiter.blocked(_limit_key(user)):
        session.rollback()
        raise _too_many()
    used = mfa.check_second_factor(session, user.id, code=body.code,
                                   recovery_code=body.recovery_code)
    if used is None:
        locked = mfa.fail_challenge(challenge)
        if locked:
            record(session, "account.mfa_challenge_locked", tenant_id=user.managed_tenant_id,
                   actor_id=user.id, target_id=user.id, details={"method": challenge.method},
                   ip=client_ip(request))
        session.commit()
        limiter.fail(_limit_key(user))
        if locked:
            raise _expired()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mã xác thực không đúng")
    mfa.consume_challenge(challenge)
    if used == "recovery":
        record(session, "account.mfa_recovery_used", tenant_id=user.managed_tenant_id,
               actor_id=user.id, target_id=user.id, ip=client_ip(request))
    limiter.reset(_limit_key(user))
    me = start_session(session, request, response, user, challenge.remember,
                       tenant_id=challenge.tenant_id, mfa_verified=True)  # commit
    response.delete_cookie(mfa.MFA_COOKIE, path=mfa.MFA_COOKIE_PATH)
    if used == "recovery":
        notify.mfa_recovery_used(mailer, user, left=mfa.recovery_codes_left(session, user.id))
    return me
