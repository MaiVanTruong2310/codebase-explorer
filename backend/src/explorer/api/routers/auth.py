"""Đăng ký, đăng nhập, đăng xuất, đăng nhập GitHub / Google, và chấp nhận lời mời (không
cần đăng nhập). Thiết kế: docs/design/auth-and-access.md mục 2."""

from __future__ import annotations

import secrets
import uuid
from typing import Annotated, Literal, Protocol
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ...auth import mfa, notify
from ...auth.accounts import AccountError, authenticate, create_tenant_with_admin
from ...auth.audit import record
from ...auth.email_flow import (
    prepare_password_reset,
    prepare_verification,
    reset_password,
    verify_email,
)
from ...auth.github import (
    STATE_COOKIE,
    STATE_TTL_SECONDS,
    GitHubAuthError,
    GitHubOAuth,
    OAuthState,
)
from ...auth.google import GoogleAuthError, GoogleOAuth
from ...auth.identity_login import (
    ExternalIdentity,
    IdentityLoginError,
    Provider,
    link_identity,
    login_with_identity,
)
from ...auth.invites import (
    EMAIL_UNVERIFIED,
    accept_invite,
    find_pending,
    has_account,
    join_invite,
)
from ...auth.onboarding import accept_terms
from ...auth.passwords import WeakPasswordError
from ...auth.sessions import COOKIE_NAME, create_session, resolve_session, revoke_by_token
from ...auth.workspaces import active_membership
from ...core.config import get_settings
from ...core.errors import NotFoundError, PlanLimitError
from ...store.models import User
from ..auth_schemas import (
    ForgotPasswordIn,
    InviteAcceptIn,
    InvitePreview,
    LoginIn,
    MeOut,
    MfaRequiredOut,
    RegisterIn,
    ResetPasswordIn,
    TokenIn,
    invite_role,
)
from ..deps import (
    Account,
    AccountDep,
    LimiterDep,
    MailerDep,
    SendLimitDep,
    SessionDep,
    client_ip,
)
from .me import me_out
from .mfa import set_challenge_cookie

router = APIRouter(tags=["auth"])


def _set_session_cookie(response: Response, raw: str, remember: bool) -> None:
    settings = get_settings()
    response.set_cookie(COOKIE_NAME, raw, httponly=True, samesite="lax",
                        secure=settings.cookie_secure, path="/",
                        max_age=settings.session_ttl_days * 86400 if remember else None)


def _start_session(db: Session, request: Request, response: Response, user: User,
                   remember: bool = True, tenant_id: uuid.UUID | None = None,
                   mfa_verified: bool = False) -> MeOut:
    """Tạo phiên mới, mở sẵn `tenant_id` (hoặc workspace tham gia gần nhất)."""
    raw, row = create_session(db, user, remember=remember,
                              user_agent=request.headers.get("user-agent"), tenant_id=tenant_id,
                              mfa_verified=mfa_verified, ip=client_ip(request))
    db.commit()
    _set_session_cookie(response, raw, remember)
    current = active_membership(db, row.tenant_id, user.id)
    return me_out(db, Account(user, row, current.tenant if current else None,
                              current.membership if current else None))


def _account_error(exc: AccountError | WeakPasswordError) -> HTTPException:
    code = (status.HTTP_409_CONFLICT if str(exc) == "email đã có tài khoản"
            else status.HTTP_400_BAD_REQUEST)
    return HTTPException(code, str(exc))


def _too_many() -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                         "đã gửi nhiều thư, thử lại sau ít phút")


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, response: Response, session: SessionDep,
             mailer: MailerDep, limiter: SendLimitDep, background: BackgroundTasks) -> MeOut:
    """Tạo tài khoản và workspace đầu tiên; người đăng ký là owner. Gửi link xác minh email
    (sau khi commit, chạy nền); chưa xác minh vẫn dùng được workspace của mình nhưng chưa
    nhận được lời mời."""
    if not limiter.allow(f"verify:{body.email.strip().lower()}", client_ip(request)):
        raise _too_many()
    try:
        user, tenant = create_tenant_with_admin(session, company_name=body.company_name,
                                                email=body.email, name=body.name,
                                                password=body.password)
    except (AccountError, WeakPasswordError) as exc:
        session.rollback()
        raise _account_error(exc) from exc
    if body.accept_terms:
        accept_terms(user)
    verification = prepare_verification(session, user)
    me = _start_session(session, request, response, user, tenant_id=tenant.id)  # commit
    if verification is not None:
        background.add_task(mailer.send, verification)
    return me


# --- Xác minh email, quên / đặt lại mật khẩu (auth/email_flow.py) ---

@router.post("/auth/email/verify")
def confirm_email(body: TokenIn, session: SessionDep) -> dict[str, str]:
    """Xác minh email bằng token trong link. Không cần đăng nhập."""
    user = verify_email(session, body.token)
    if user is None:
        session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "link xác minh không hợp lệ, đã dùng hoặc đã hết hạn")
    session.commit()
    return {"email": user.email}


@router.post("/auth/password/forgot", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(body: ForgotPasswordIn, request: Request, session: SessionDep,
                    mailer: MailerDep, limiter: SendLimitDep,
                    background: BackgroundTasks) -> dict[str, bool]:
    """Gửi link đặt lại mật khẩu nếu email có tài khoản. Luôn trả cùng một kết quả (không lộ
    email nào đã đăng ký); 429 khi gửi quá nhiều cho cùng email hoặc cùng IP. Thư được gửi
    nền sau khi đã trả lời: gửi ngay thì email có tài khoản chậm hơn hẳn email không có (một
    cuộc gọi mạng), người ngoài đo thời gian để dò ra email nào đã đăng ký."""
    if not limiter.allow(f"reset:{body.email.strip().lower()}", client_ip(request)):
        raise _too_many()
    message = prepare_password_reset(session, body.email)
    session.commit()
    if message is not None:
        background.add_task(mailer.send, message)
    return {"accepted": True}


@router.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password_with_token(body: ResetPasswordIn, request: Request, session: SessionDep,
                              mailer: MailerDep) -> Response:
    """Đặt mật khẩu mới bằng token trong link. Mọi phiên cũ bị thu hồi; người dùng đăng nhập
    lại bằng mật khẩu mới. Gửi thư báo mật khẩu đã đổi."""
    try:
        user = reset_password(session, body.token, body.password)
    except WeakPasswordError as exc:
        session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if user is None:
        session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "link đặt lại mật khẩu không hợp lệ, đã dùng hoặc đã hết hạn")
    record(session, "account.password_reset", actor_id=user.id, target_id=user.id,
           ip=client_ip(request))
    session.commit()
    notify.password_changed(mailer, user, via_reset=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, session: SessionDep,
          limiter: LimiterDep) -> MeOut | MfaRequiredOut:
    """Đăng nhập bằng email và mật khẩu. Tài khoản bật xác thực 2 lớp thì chưa tạo phiên:
    trả `mfa_required` và cookie bước chờ, giao diện hỏi mã rồi gọi `/auth/mfa/verify`."""
    email_key = f"email:{body.email.strip().lower()}"
    ip_key = f"ip:{request.client.host if request.client else '-'}"
    if limiter.blocked(email_key, ip_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "đăng nhập sai quá nhiều lần, thử lại sau")
    user = authenticate(session, body.email, body.password)
    if user is None:
        limiter.fail(email_key, ip_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "email hoặc mật khẩu không đúng")
    limiter.reset(email_key)
    if mfa.is_enabled(session, user.id):
        raw = mfa.create_challenge(session, user, method="password", remember=body.remember)
        session.commit()
        set_challenge_cookie(response, raw)
        return MfaRequiredOut(expires_in=int(mfa.CHALLENGE_TTL.total_seconds()))
    return _start_session(session, request, response, user, body.remember)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, session: SessionDep) -> Response:
    """Thu hồi phiên của cookie hiện tại (nếu có) và xoá cookie. Luôn thành công."""
    raw = request.cookies.get(COOKIE_NAME)
    if raw:
        revoke_by_token(session, raw)
        session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


# --- Lời mời (công khai, xác định bằng token trong link) ---

@router.get("/invites/{token}")
def preview_invite(token: str, session: SessionDep) -> InvitePreview:
    found = find_pending(session, token)
    if found is None:
        raise NotFoundError("invite")
    inv, tenant = found
    return InvitePreview(email=inv.email, name=inv.name, role=invite_role(inv.role),
                         tenant_name=tenant.name, expires_at=inv.expires_at,
                         has_account=has_account(session, inv))


@router.post("/invites/{token}/accept", status_code=status.HTTP_201_CREATED)
def accept(token: str, body: InviteAcceptIn, request: Request, response: Response,
           session: SessionDep, mailer: MailerDep, background: BackgroundTasks) -> MeOut:
    """Tạo tài khoản mới bằng mật khẩu và vào workspace. Email đã có tài khoản trả 409:
    đăng nhập tài khoản đó rồi gọi `/join`. Có link không có nghĩa là sở hữu email (link có
    thể được chuyển tay), nên vẫn gửi thư xác minh."""
    found = find_pending(session, token)
    if found is None:
        raise NotFoundError("invite")
    inv = found[0]
    try:
        user = accept_invite(session, inv, name=body.name, password=body.password)
    except (AccountError, WeakPasswordError) as exc:
        session.rollback()
        raise _account_error(exc) from exc
    if body.accept_terms:
        accept_terms(user)
    verification = prepare_verification(session, user)
    me = _start_session(session, request, response, user, tenant_id=inv.tenant_id)  # commit
    if verification is not None:
        background.add_task(mailer.send, verification)
    return me


@router.post("/invites/{token}/join")
def join(token: str, session: SessionDep, account: AccountDep) -> MeOut:
    """Tài khoản đang đăng nhập nhận lời mời và chuyển phiên sang workspace đó. Email tài
    khoản phải trùng email lời mời và đã xác minh (403, chi tiết `email_unverified` thì giao
    diện mời gửi lại thư xác minh)."""
    if account.session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chưa đăng nhập")
    found = find_pending(session, token)
    if found is None:
        raise NotFoundError("invite")
    inv = found[0]
    try:
        join_invite(session, inv, account.user)
    except AccountError as exc:
        session.rollback()
        code = (status.HTTP_403_FORBIDDEN
                if str(exc) in ("lời mời gửi tới email khác", EMAIL_UNVERIFIED)
                else status.HTTP_409_CONFLICT)
        raise HTTPException(code, str(exc)) from exc
    account.session.tenant_id = inv.tenant_id
    session.commit()
    current = active_membership(session, inv.tenant_id, account.user.id)
    assert current is not None
    return me_out(session, Account(account.user, account.session, current.tenant,
                                   current.membership))


# --- Đăng nhập GitHub / Google (OAuth, dùng chung một luồng) ---

class OAuthClient(Protocol):
    def authorize_url(self, st: OAuthState) -> str: ...
    def exchange_code(self, code: str, verifier: str) -> str: ...
    def fetch_identity(self, token: str) -> ExternalIdentity: ...


_PROVIDER_NAMES: dict[Provider, str] = {"github": "GitHub", "google": "Google"}
_OAUTH_ERRORS = (GitHubAuthError, GoogleAuthError)


def get_github() -> GitHubOAuth | None:
    """Test thay dependency này để giả lập GitHub."""
    settings = get_settings()
    return GitHubOAuth(settings) if settings.github_enabled else None


def get_google() -> GoogleOAuth | None:
    """Test thay dependency này để giả lập Google."""
    settings = get_settings()
    return GoogleOAuth(settings) if settings.google_enabled else None


GitHubDep = Annotated[GitHubOAuth | None, Depends(get_github)]
GoogleDep = Annotated[GoogleOAuth | None, Depends(get_google)]
ModeParam = Query(default="login")
InviteParam = Query(default=None, max_length=200)
CodeParam = Query(default=None, max_length=2000)
StateParam = Query(default=None, max_length=200)
ErrorParam = Query(default=None, max_length=100)


@router.get("/auth/providers")
def providers(github: GitHubDep, google: GoogleDep) -> dict[str, bool]:
    """Cách đăng nhập đang bật, để giao diện chỉ hiện nút dùng được."""
    return {"password": True, "github": github is not None, "google": google is not None}


def _redirect(path: str, **query: str) -> RedirectResponse:
    """Chỉ chuyển hướng về đường dẫn cố định trong ứng dụng, không nhận URL từ tham số."""
    url = get_settings().app_base_url.rstrip("/") + path
    if query:
        url += "?" + urlencode(query)
    return RedirectResponse(url, status.HTTP_302_FOUND)


def _cookie_path(provider: Provider) -> str:
    return f"/api/auth/{provider}"


def _not_configured(provider: Provider) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND,
                         f"chưa cấu hình đăng nhập {_PROVIDER_NAMES[provider]}")


def _oauth_start(provider: Provider, client: OAuthClient | None, mode: str,
                 invite: str | None) -> RedirectResponse:
    if client is None:
        raise _not_configured(provider)
    st = OAuthState.new(mode, invite if mode == "login" else None)
    response = RedirectResponse(client.authorize_url(st), status.HTTP_302_FOUND)
    response.set_cookie(STATE_COOKIE, st.encode(), max_age=STATE_TTL_SECONDS, httponly=True,
                        samesite="lax", secure=get_settings().cookie_secure,
                        path=_cookie_path(provider))
    return response


def _oauth_callback(provider: Provider, client: OAuthClient | None, request: Request,
                    db: Session, code: str | None, state: str | None,
                    error: str | None) -> Response:
    if client is None:
        raise _not_configured(provider)
    saved = OAuthState.decode(request.cookies.get(STATE_COOKIE, ""))
    response = _oauth_result(provider, client, request, db, saved, code, state, error)
    response.delete_cookie(STATE_COOKIE, path=_cookie_path(provider))
    return response


def _oauth_result(provider: Provider, client: OAuthClient, request: Request, db: Session,
                  saved: OAuthState | None, code: str | None, state: str | None,
                  error: str | None) -> Response:
    fail_path = "/login"
    if saved is not None and saved.mode == "link":
        fail_path = "/profile"
    if saved is None or not state or not secrets.compare_digest(saved.state, state):
        return _redirect(fail_path, error=f"{provider}_state")
    if error or not code:
        return _redirect(fail_path, error=f"{provider}_denied")
    try:
        identity = client.fetch_identity(client.exchange_code(code, saved.verifier))
    except _OAUTH_ERRORS:
        return _redirect(fail_path, error=f"{provider}_failed")

    if saved.mode == "link":
        raw = request.cookies.get(COOKIE_NAME)
        active = resolve_session(db, raw, client_ip(request)) if raw else None
        if active is None:
            return _redirect("/login", error="login_required")
        try:
            link_identity(db, active.user, provider, identity)
        except IdentityLoginError as exc:
            db.rollback()
            return _redirect("/profile", error=exc.code)
        db.commit()
        return _redirect("/profile", **{provider: "linked"})

    try:
        result = login_with_identity(db, provider, identity, invite_token=saved.invite)
    except IdentityLoginError as exc:
        db.rollback()
        return _redirect(fail_path, error=exc.code)
    except AccountError:
        db.rollback()
        return _redirect(fail_path, error="email_exists")
    except PlanLimitError:
        # Nhận lời mời khi workspace đã hết seat (hạ gói sau khi mời).
        db.rollback()
        return _redirect(fail_path, error="invite_seat_limit")
    if mfa.is_enabled(db, result.user.id):
        # Tài khoản bật xác thực 2 lớp: chưa tạo phiên, về trang đăng nhập để nhập mã.
        try:
            raw_challenge = mfa.create_challenge(db, result.user, method=provider,
                                                 remember=True, tenant_id=result.tenant_id)
        except mfa.MfaUnavailableError:
            db.rollback()
            return _redirect(fail_path, error="mfa_unavailable")
        db.commit()
        response = _redirect("/login", mfa=provider)
        set_challenge_cookie(response, raw_challenge)
        return response
    # `login` báo cho giao diện biết vừa đăng nhập xong để nạp hồ sơ từ /api/me. Luôn về
    # /welcome: trang này nạp hồ sơ, hỏi thêm thông tin nếu tài khoản còn thiếu, rồi chuyển
    # vào console. Không về /app (Demo Sandbox, dữ liệu mẫu) và không về thẳng /console vì
    # lúc đó trình duyệt chưa có phiên nên trang được bảo vệ sẽ chuyển sang /login.
    response = _redirect("/welcome", login=provider)
    raw_token, _row = create_session(db, result.user, remember=True,
                                     user_agent=request.headers.get("user-agent"),
                                     tenant_id=result.tenant_id, ip=client_ip(request))
    db.commit()
    _set_session_cookie(response, raw_token, remember=True)
    return response


@router.get("/auth/github/start")
def github_start(github: GitHubDep, mode: Literal["login", "link"] = ModeParam,
                 invite: str | None = InviteParam) -> RedirectResponse:
    return _oauth_start("github", github, mode, invite)


@router.get("/auth/github/callback")
def github_callback(request: Request, session: SessionDep, github: GitHubDep,
                    code: str | None = CodeParam, state: str | None = StateParam,
                    error: str | None = ErrorParam) -> Response:
    return _oauth_callback("github", github, request, session, code, state, error)


@router.get("/auth/google/start")
def google_start(google: GoogleDep, mode: Literal["login", "link"] = ModeParam,
                 invite: str | None = InviteParam) -> RedirectResponse:
    return _oauth_start("google", google, mode, invite)


@router.get("/auth/google/callback")
def google_callback(request: Request, session: SessionDep, google: GoogleDep,
                    code: str | None = CodeParam, state: str | None = StateParam,
                    error: str | None = ErrorParam) -> Response:
    return _oauth_callback("google", google, request, session, code, state, error)
