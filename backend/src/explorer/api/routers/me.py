"""Người dùng hiện tại: hồ sơ, đổi mật khẩu, phiên đăng nhập, gỡ liên kết GitHub / Google."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func
from starlette.concurrency import run_in_threadpool

from ...auth import mfa, notify
from ...auth.audit import record
from ...auth.avatar import MAX_AVATAR_BYTES, InvalidAvatarError, validate_avatar
from ...auth.email_flow import RESET, invalidate_tokens, is_verified, prepare_verification
from ...auth.identity_login import IdentityLoginError, Provider, identity_of, unlink_identity
from ...auth.login_ips import IpView, is_company_member, own_view, present
from ...auth.managed import clear_temp_password, temp_password_expired
from ...auth.onboarding import (
    OnboardingError,
    complete_onboarding,
    onboarding_step,
    profile_gaps,
)
from ...auth.passwords import WeakPasswordError, hash_password, verify_password
from ...auth.policy import mfa_missing
from ...auth.rbac import MANAGER_ROLES
from ...auth.sessions import list_sessions, now, revoke_all, revoke_session
from ...auth.workspaces import active_membership
from ...billing.contracts import tenant_contract_status
from ...billing.period import effective_plan
from ...connector import oauth_store
from ...core.config import get_settings
from ...core.errors import NotFoundError
from ...github.installations import has_active_installation
from ...store.models import User
from ..auth_schemas import (
    LoginIpsOut,
    LoginIpsPrefIn,
    McpGrantOut,
    MeOut,
    OnboardingIn,
    OnboardingStep,
    PasswordChangeIn,
    ProfileIn,
    SessionOut,
    workspace_role,
)
from ..body import BodyTooLargeError, read_limited
from ..deps import (
    Account,
    AccountDep,
    LimiterDep,
    MailerDep,
    Principal,
    SendLimitDep,
    SessionDep,
    client_ip,
)

router = APIRouter(prefix="/me", tags=["me"])


def me_out(session: SessionDep, who: Account | Principal) -> MeOut:
    """Hồ sơ tài khoản và workspace đang chọn (các trường tenant_* là None khi chưa có)."""
    user, tenant, membership = who.user, who.tenant, who.membership
    github = identity_of(session, user, "github")
    google = identity_of(session, user, "google")
    has_workspace = tenant is not None
    contract = tenant_contract_status(session, tenant, now()) if tenant is not None else None
    step = onboarding_step(user, has_workspace=has_workspace)
    connect_required = (
        tenant is not None and membership is not None
        and membership.role in MANAGER_ROLES
        and get_settings().github_connect_enforced
        and not has_active_installation(session, tenant.id))
    return MeOut(id=user.id, email=user.email, name=user.name, job_title=user.job_title,
                 role=workspace_role(membership.role) if membership else None,
                 tenant_id=tenant.id if tenant else None,
                 tenant_name=tenant.name if tenant else None,
                 tenant_slug=tenant.slug if tenant else None,
                 # /me đi qua AccountDep (không hạ gói quá hạn), nên đọc gói hiệu lực.
                 plan=effective_plan(tenant) if tenant else None,
                 has_password=user.password_hash is not None,
                 github_login=github.login if github else None,
                 google_email=google.login if google else None,
                 auth="session" if who.session is not None else "test-account",
                 onboarding=_onboarding_step(step),
                 profile_missing=profile_gaps(user, has_workspace=has_workspace),
                 email_verified=user.email_verified_at is not None,
                 mfa_enabled=mfa.is_enabled(session, user.id),
                 github_connect_required=connect_required,
                 avatar_url=_avatar_url(user),
                 account_kind="managed" if user.account_kind == "managed" else "personal",
                 must_change_password=user.must_change_password,
                 contract_state=contract.state if contract else None,
                 contract_ends_at=contract.ends_at if contract else None,
                 mfa_setup_required=tenant is not None and mfa_missing(session, tenant, user))


def _avatar_url(user: User) -> str | None:
    """Đường dẫn ảnh đại diện; `v` là thời điểm đổi ảnh để cache không giữ ảnh cũ."""
    if user.avatar_type is None or user.avatar_updated_at is None:
        return None
    return f"/api/me/avatar?v={int(user.avatar_updated_at.timestamp())}"


def _onboarding_step(value: str | None) -> OnboardingStep | None:
    if value == "workspace":
        return "workspace"
    if value == "profile":
        return "profile"
    return None


def _require_session(who: Account | Principal) -> uuid.UUID:
    if who.session is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "tài khoản test không có phiên đăng nhập")
    return who.session.id


@router.get("")
def me(session: SessionDep, account: AccountDep) -> MeOut:
    return me_out(session, account)


@router.patch("")
def update_profile(body: ProfileIn, session: SessionDep, account: AccountDep) -> MeOut:
    user = account.user
    if body.name is not None:
        user.name = body.name.strip()
    if "job_title" in body.model_fields_set:
        user.job_title = (body.job_title or "").strip() or None
    session.commit()
    return me_out(session, account)


@router.get("/avatar")
def get_avatar(account: AccountDep) -> Response:
    """Ảnh đại diện của chính mình. 404 khi chưa đặt."""
    user = account.user
    if user.avatar_type is None or user.avatar_data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "chưa có ảnh đại diện")
    return Response(content=user.avatar_data, media_type=user.avatar_type,
                    headers={"X-Content-Type-Options": "nosniff"})


@router.put("/avatar")
async def set_avatar(request: Request, session: SessionDep, account: AccountDep) -> MeOut:
    """Đặt ảnh đại diện: body là bytes thô của ảnh PNG, JPEG hoặc WebP, tối đa 256 KB. Loại
    ảnh nhận diện từ nội dung, không theo Content-Type. 400 khi ảnh không hợp lệ; 413 khi
    quá lớn."""
    _require_session(account)
    # Trả kết nối về pool trước khi đọc body (client chậm có thể giữ hàng phút); lệnh DB đồng
    # bộ chạy trong threadpool, không chạy thẳng trên event loop.
    await run_in_threadpool(session.commit)
    try:
        data = await read_limited(request, MAX_AVATAR_BYTES)
    except BodyTooLargeError:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "ảnh quá lớn") from None
    try:
        kind = validate_avatar(data)
    except InvalidAvatarError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    def save() -> MeOut:
        user = account.user
        user.avatar_data = data
        user.avatar_type = kind
        user.avatar_updated_at = func.now()
        session.commit()
        session.refresh(user)
        return me_out(session, account)

    return await run_in_threadpool(save)


@router.delete("/avatar")
def delete_avatar(session: SessionDep, account: AccountDep) -> MeOut:
    """Xoá ảnh đại diện, quay về chữ cái đầu tên."""
    _require_session(account)
    user = account.user
    user.avatar_data = None
    user.avatar_type = None
    user.avatar_updated_at = None
    session.commit()
    return me_out(session, account)


@router.post("/onboarding")
def onboarding(body: OnboardingIn, session: SessionDep, account: AccountDep) -> MeOut:
    """Hoàn tất hồ sơ sau lần đăng nhập đầu bằng GitHub/Google (auth/onboarding.py). Bước
    `workspace` tạo workspace mới (người dùng là owner) và chuyển phiên sang đó.

    409 khi tài khoản không còn bước nào cần làm; 400 khi thiếu dữ liệu hoặc chưa đồng ý
    điều khoản."""
    user = account.user
    has_workspace = account.tenant is not None
    if onboarding_step(user, has_workspace=has_workspace) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "tài khoản đã hoàn tất hồ sơ")
    try:
        created = complete_onboarding(session, user, has_workspace=has_workspace,
                                      name=body.name, job_title=body.job_title,
                                      company_name=body.company_name,
                                      accepted_terms=body.accept_terms)
    except OnboardingError as exc:
        session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    tenant, membership = account.tenant, account.membership
    if created is not None:
        if account.session is not None:
            account.session.tenant_id = created
        row = active_membership(session, created, user.id)
        assert row is not None
        tenant, membership = row.tenant, row.membership
    session.commit()
    return me_out(session, Account(user, account.session, tenant, membership))


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChangeIn, request: Request, session: SessionDep,
                    account: AccountDep, mailer: MailerDep, limiter: LimiterDep) -> Response:
    """Đổi mật khẩu và thu hồi mọi phiên khác của user (giữ phiên hiện tại). Gửi thư báo tới
    email của tài khoản: nếu kẻ khác đang giữ phiên và đổi mật khẩu, chủ thật biết để đặt
    lại."""
    current = _require_session(account)
    user: User = account.user
    # Kẻ giữ phiên (cookie bị đánh cắp) có thể dò mật khẩu hiện tại ở đây: đếm lần sai như đăng
    # nhập, theo tài khoản và theo IP.
    key, ip_key = f"pw:{user.id}", f"pw-ip:{client_ip(request)}"
    if limiter.blocked(key, ip_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "nhập sai mật khẩu quá nhiều lần, thử lại sau ít phút")
    if not verify_password(user.password_hash, body.current_password):
        limiter.fail(key, ip_key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mật khẩu hiện tại không đúng")
    limiter.reset(key)
    if temp_password_expired(user, now()):
        # Đăng nhập lúc mật khẩu tạm còn hạn rồi đợi quá hạn: không kích hoạt được bằng mật
        # khẩu tạm đã hết hạn, như ở /auth/login. Nhờ admin cấp lại.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "temp_password_expired")
    if user.must_change_password and body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "mật khẩu mới phải khác mật khẩu tạm")
    try:
        user.password_hash = hash_password(body.new_password)
    except WeakPasswordError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    clear_temp_password(user)  # tự đặt mật khẩu mới: hết trạng thái mật khẩu tạm
    revoke_all(session, user.id, keep=current)
    # Link quên mật khẩu cấp trước đó (có thể nằm trong hộp thư đã lộ) không còn dùng được.
    invalidate_tokens(session, user.id, RESET)
    record(session, "account.password_changed", tenant_id=user.managed_tenant_id,
           actor_id=user.id, target_id=user.id, ip=client_ip(request))
    session.commit()
    notify.password_changed(mailer, user, via_reset=False)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/email/verification", status_code=status.HTTP_202_ACCEPTED)
def resend_verification(request: Request, session: SessionDep, account: AccountDep,
                        mailer: MailerDep, limiter: SendLimitDep) -> dict[str, bool]:
    """Gửi lại link xác minh email. 409 khi email đã xác minh, 429 khi gửi quá nhiều."""
    user = account.user
    if is_verified(user):
        raise HTTPException(status.HTTP_409_CONFLICT, "email đã được xác minh")
    if not limiter.allow(f"verify:{user.email.lower()}", client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "đã gửi nhiều thư, thử lại sau ít phút")
    message = prepare_verification(session, user)
    session.commit()  # token đã vào DB rồi mới gửi thư mang link của nó
    sent = mailer.send(message) if message is not None else False
    return {"sent": sent}


def _sessions_out(db: SessionDep, account: Account, view: IpView) -> list[SessionOut]:
    current = account.session.id if account.session else None
    return [SessionOut(id=s.id, user_agent=s.user_agent, created_at=s.created_at,
                       last_seen_at=s.last_seen_at, expires_at=s.expires_at,
                       current=s.id == current, ip=present(s.last_ip, view),
                       login_ip=present(s.login_ip, view))
            for s in list_sessions(db, account.user.id)]


@router.get("/sessions")
def sessions(session: SessionDep, account: AccountDep) -> list[SessionOut]:
    """Phiên còn hiệu lực; IP theo cùng chính sách với `GET /me/login-ips`."""
    return _sessions_out(session, account, own_view(session, account.user))


@router.get("/login-ips")
def login_ips(session: SessionDep, account: AccountDep) -> LoginIpsOut:
    """IP các phiên của chính mình (auth/login_ips.py): tài khoản cá nhân tự chọn hiện/ẩn;
    tài khoản thuộc workspace công ty chỉ thấy phần đuôi."""
    view = own_view(session, account.user)
    return LoginIpsOut(view=view, can_toggle=view != "masked",
                       retention_days=get_settings().login_ip_retention_days,
                       sessions=_sessions_out(session, account, view))


@router.put("/login-ips")
def set_login_ips(body: LoginIpsPrefIn, session: SessionDep,
                  account: AccountDep) -> LoginIpsOut:
    """Tài khoản cá nhân hiện hoặc ẩn IP của mình. 409 khi tài khoản thuộc workspace công ty
    (luôn chỉ thấy phần đuôi, không mở ra được)."""
    if is_company_member(session, account.user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "company_managed")
    account.user.show_login_ips = body.show
    session.commit()
    return login_ips(session, account)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(session_id: uuid.UUID, session: SessionDep, account: AccountDep) -> Response:
    if not revoke_session(session, account.user.id, session_id):
        raise NotFoundError("session")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/mcp-tokens")
def mcp_tokens(session: SessionDep, account: AccountDep) -> list[McpGrantOut]:
    """Các kết nối MCP (Claude...) đang được uỷ quyền thay mình, ở mọi workspace."""
    return [McpGrantOut(family_id=g.family_id, client_name=g.client_name,
                        workspace_id=g.tenant_id, workspace_name=g.tenant_name, scope=g.scope,
                        created_at=g.created_at, last_used_at=g.last_used_at,
                        expires_at=g.expires_at)
            for g in oauth_store.list_grants(session, account.user.id, now())]


@router.delete("/mcp-tokens/{family_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_mcp_token(family_id: uuid.UUID, request: Request, session: SessionDep,
                     account: AccountDep) -> Response:
    """Thu hồi một kết nối MCP: access và refresh token của cả họ hết hiệu lực ngay."""
    tenant_id = oauth_store.revoke_user_family(session, account.user.id, family_id, now())
    if tenant_id is None:
        # Không có, hoặc đã thu hồi rồi: không ghi audit trùng.
        raise NotFoundError("mcp token")
    # Ghi vào workspace của kết nối để quản trị viên thấy ở nhật ký và file xuất.
    record(session, "account.mcp_token_revoked", tenant_id=tenant_id,
           actor_id=account.user.id, target_id=account.user.id,
           details={"family_id": str(family_id)}, ip=client_ip(request))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/identities/{provider}", status_code=status.HTTP_204_NO_CONTENT)
def unlink(provider: Provider, session: SessionDep, account: AccountDep) -> Response:
    """Gỡ liên kết GitHub hoặc Google; từ chối nếu đó là cách đăng nhập cuối cùng."""
    try:
        removed = unlink_identity(session, account.user, provider)
    except IdentityLoginError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "cần đặt mật khẩu hoặc liên kết cách đăng nhập khác trước khi "
                            "gỡ liên kết này") from exc
    if not removed:
        raise NotFoundError("identity")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
