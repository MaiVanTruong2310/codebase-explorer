"""Endpoint OAuth 2.0 của MCP connector.

Đường dẫn (địa chỉ công khai lấy theo `app_base_url`; giao diện chuyển tiếp `/api` và
`/.well-known` tới backend, nên cookie phiên web dùng được ở trang đồng ý):

- `GET /.well-known/oauth-protected-resource[/api/mcp]` (RFC 9728)
- `GET /.well-known/oauth-authorization-server` (RFC 8414)
- `POST /api/oauth/register` (RFC 7591, chỉ public client)
- `GET|POST /api/oauth/authorize`: trang đồng ý, dùng phiên web hiện có (cookie)
- `POST /api/oauth/token`: `authorization_code` (PKCE S256) và `refresh_token`
- `POST /api/oauth/revoke` (RFC 7009)

Giai đoạn 1 chỉ hỗ trợ Dynamic Client Registration; Client ID Metadata Document để sau
(docs/design/mcp-server.md mục 4.2). Trang đồng ý ở giai đoạn này là HTML do backend
dựng (khung và nền hạt ở `consent_page.py`, không JavaScript); giai đoạn 2 chuyển sang React.

`/token` và `/revoke` nhận `application/x-www-form-urlencoded` (Claude gửi dạng này), đọc thân
request trực tiếp để không cần thêm thư viện xử lý form.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import uuid
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..api.deps import SessionDep, client_ip
from ..auth.policy import enforce_workspace_access
from ..auth.sessions import COOKIE_NAME, now, resolve_session
from ..auth.workspaces import active_membership, workspaces_of
from ..billing.contracts import limits_for
from ..core.config import get_settings
from ..core.errors import PlanLimitError
from ..core.plans import require_mcp
from ..store.models import OAuthClient
from . import consent_page
from . import oauth_store as store
from .oauth_store import OAuthError

well_known = APIRouter(tags=["mcp-oauth"], include_in_schema=False)
router = APIRouter(prefix="/oauth", tags=["mcp-oauth"], include_in_schema=False)

FORM_TYPE = "application/x-www-form-urlencoded"
MAX_FORM_BYTES = 16_384
# Tham số của bước uỷ quyền được giữ lại qua trang đồng ý (trường ẩn).
AUTHORIZE_PARAMS = ("response_type", "client_id", "redirect_uri", "scope", "state",
                    "code_challenge", "code_challenge_method", "resource")
_HTML_HEADERS = {"X-Frame-Options": "DENY",
                 # Script duy nhất được chạy là đoạn cố định của trang đồng ý (theo mã băm).
                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                                            f"script-src {consent_page.SCRIPT_SOURCE}; "
                                            "form-action 'self' https: http://localhost:* "
                                            "http://127.0.0.1:* http://[::1]:*; "
                                            "frame-ancestors 'none'",
                 "Referrer-Policy": "no-referrer"}


def _enabled() -> None:
    if not get_settings().mcp_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "không tìm thấy")


def _oauth_error(exc: OAuthError) -> JSONResponse:
    return JSONResponse({"error": exc.error, "error_description": exc.description},
                        status_code=exc.status, headers={"Cache-Control": "no-store"})


async def _read_form(request: Request) -> dict[str, str]:
    if not request.headers.get("content-type", "").lower().startswith(FORM_TYPE):
        raise OAuthError("invalid_request", f"Content-Type phải là {FORM_TYPE}")
    # Đọc theo từng đoạn và dừng ngay khi vượt giới hạn, không gom cả thân vào RAM trước.
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FORM_BYTES:
            raise OAuthError("invalid_request", "request quá lớn")
    form: dict[str, str] = {}
    for key, value in parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True):
        if key in form:  # RFC 6749 mục 3.1: không được lặp tham số
            raise OAuthError("invalid_request", f"tham số {key} bị lặp")
        form[key] = value
    return form


# ---- metadata -----------------------------------------------------------------------------


def _resource_metadata() -> dict[str, Any]:
    settings = get_settings()
    return {"resource": settings.mcp_resource_url,
            "authorization_servers": [settings.mcp_issuer],
            "scopes_supported": list(store.SCOPES),
            "bearer_methods_supported": ["header"],
            "resource_name": "Codebase Explorer"}


@well_known.get("/.well-known/oauth-protected-resource")
@well_known.get("/.well-known/oauth-protected-resource/api/mcp")
def protected_resource() -> dict[str, Any]:
    _enabled()
    return _resource_metadata()


@well_known.get("/.well-known/oauth-authorization-server")
def authorization_server() -> dict[str, Any]:
    _enabled()
    base = get_settings().mcp_issuer
    return {"issuer": base,
            "authorization_endpoint": f"{base}/api/oauth/authorize",
            "token_endpoint": f"{base}/api/oauth/token",
            "registration_endpoint": f"{base}/api/oauth/register",
            "revocation_endpoint": f"{base}/api/oauth/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "revocation_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [*store.SCOPES, store.OFFLINE_ACCESS],
            "authorization_response_iss_parameter_supported": True}


# ---- đăng ký client -----------------------------------------------------------------------


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(request: Request) -> Response:
    _enabled()
    limiter = request.app.state.oauth_register_limiter
    ip = client_ip(request)
    # Đếm mọi lần thử (kể cả lỗi) và kiểm-ghi một bước, trước khi đọc thân hay đụng DB.
    if not limiter.hit(ip):
        return JSONResponse({"error": "slow_down", "error_description": "thử lại sau"},
                            status_code=status.HTTP_429_TOO_MANY_REQUESTS)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_FORM_BYTES:
            return _oauth_error(OAuthError("invalid_client_metadata", "request quá lớn"))
    try:
        body = json.loads(raw)
    except ValueError:
        return _oauth_error(OAuthError("invalid_client_metadata", "thân request phải là JSON"))
    if not isinstance(body, dict):
        return _oauth_error(OAuthError("invalid_client_metadata", "thân request phải là object"))
    method = body.get("token_endpoint_auth_method", "none")
    grants = body.get("grant_types", ["authorization_code"])
    if method != "none":
        return _oauth_error(OAuthError("invalid_client_metadata",
                                       "chỉ hỗ trợ public client (token_endpoint_auth_method=none)"))
    if (not isinstance(grants, list) or not all(isinstance(g, str) for g in grants)
            or not set(grants) <= {"authorization_code", "refresh_token"}):
        return _oauth_error(OAuthError("invalid_client_metadata", "grant_types không hỗ trợ"))
    uris = body.get("redirect_uris")
    name = body.get("client_name")

    def work() -> dict[str, Any]:
        with request.app.state.session_factory() as db:
            client = store.register_client(db, uris if isinstance(uris, list) else [],
                                           name if isinstance(name, str) else None)
            # Mỗi lần đăng ký mới cũng dọn dữ liệu OAuth đã hết hạn (không cần job riêng).
            store.purge_stale(db, now())
            db.commit()
            return {"client_id": client.client_id,
                    "client_id_issued_at": int(now().timestamp()),
                    "client_name": client.client_name,
                    "redirect_uris": client.redirect_uris,
                    "token_endpoint_auth_method": "none",
                    "grant_types": ["authorization_code", "refresh_token"],
                    "response_types": ["code"]}

    try:
        result = await run_in_threadpool(work)
    except OAuthError as exc:
        return _oauth_error(exc)
    return JSONResponse(result, status_code=status.HTTP_201_CREATED)


# ---- uỷ quyền -----------------------------------------------------------------------------


def _page(title: str, lead: str, body: str = "", code: int = 200,
          state: consent_page.State = "ready") -> HTMLResponse:
    return HTMLResponse(consent_page.render(title, lead, body, state), status_code=code,
                        headers=_HTML_HEADERS)


def _error_page(message: str) -> HTMLResponse:
    return _page("Không kết nối được", html.escape(message), code=400)


def _redirect(redirect_uri: str, params: dict[str, str]) -> RedirectResponse:
    parts = urlsplit(redirect_uri)
    query = "&".join(q for q in (parts.query, urlencode(params)) if q)
    return RedirectResponse(urlunsplit(parts._replace(query=query)), status.HTTP_302_FOUND)


def _csrf(cookie: str, params: dict[str, str]) -> str:
    """Khoá bằng token phiên web (trang khác không đọc được cookie httponly), gắn với đúng bộ
    tham số của lần uỷ quyền này."""
    message = "|".join(params.get(k, "") for k in AUTHORIZE_PARAMS).encode()
    return hmac.new(cookie.encode(), message, hashlib.sha256).hexdigest()


def _validate(db: Session, params: dict[str, str]) -> tuple[OAuthClient | None, str | None]:
    """Kiểm client và redirect_uri trước: sai thì hiện trang lỗi, KHÔNG chuyển hướng (RFC 6749
    mục 4.1.2.1). Trả (client, None) khi hợp lệ, hoặc (None, thông điệp)."""
    client = store.get_client(db, params.get("client_id", ""))
    if client is None:
        return None, "Ứng dụng (client_id) không hợp lệ. Hãy thêm lại connector."
    redirect_uri = params.get("redirect_uri", "")
    if not redirect_uri or not store.redirect_allowed(client.redirect_uris, redirect_uri):
        return None, "redirect_uri không khớp với ứng dụng đã đăng ký."
    return client, None


def _request_error(params: dict[str, str]) -> OAuthError | None:
    """Lỗi tham số trả về client qua redirect (sau khi client và redirect_uri đã hợp lệ)."""
    if params.get("response_type") != "code":
        return OAuthError("unsupported_response_type", "chỉ hỗ trợ response_type=code")
    if not store.valid_challenge(params.get("code_challenge"),
                                 params.get("code_challenge_method")):
        return OAuthError("invalid_request", "cần PKCE với code_challenge_method=S256")
    if not store.resource_ok(params.get("resource")):
        return OAuthError("invalid_target", "resource không phải MCP server này")
    try:
        store.parse_scope(params.get("scope"))
    except OAuthError as exc:
        return exc
    return None


def _error_redirect(params: dict[str, str], exc: OAuthError) -> RedirectResponse:
    out = {"error": exc.error, "error_description": exc.description,
           "iss": get_settings().mcp_issuer}
    if params.get("state"):
        out["state"] = params["state"]
    return _redirect(params["redirect_uri"], out)


@router.get("/authorize")
def authorize_page(request: Request, db: SessionDep) -> Response:
    _enabled()
    params = {k: v for k in AUTHORIZE_PARAMS if (v := request.query_params.get(k)) is not None}
    client, problem = _validate(db, params)
    if client is None:
        return _error_page(problem or "")
    if (err := _request_error(params)) is not None:
        return _error_redirect(params, err)
    raw = request.cookies.get(COOKIE_NAME, "")
    active = resolve_session(db, raw, client_ip(request)) if raw else None
    settings = get_settings()
    if active is None:
        login = html.escape(f"{settings.app_base_url.rstrip('/')}/login")
        return _page("Đăng nhập để kết nối",
                     f"Hãy <a href='{login}' target='_blank' rel='noopener'>đăng nhập "
                     "Codebase Explorer</a> trong trình duyệt này, rồi tải lại trang này.")
    workspaces = workspaces_of(db, active.user.id)
    if not workspaces:
        return _page("Chưa có workspace", "Tài khoản chưa thuộc workspace nào.")
    scope = store.parse_scope(params.get("scope"))
    hidden = "".join(f"<input type='hidden' name='{k}' value='{html.escape(v, quote=True)}'>"
                     for k, v in params.items())
    current = active.tenant.id if active.tenant else None
    options = "".join(
        f"<option value='{w.tenant.id}'{' selected' if w.tenant.id == current else ''}>"
        f"{html.escape(w.tenant.name)}</option>" for w in workspaces)
    hostname = urlsplit(params["redirect_uri"]).hostname or ""
    host = f"<code>{html.escape(hostname)}</code>"
    if hostname in ("localhost", "127.0.0.1", "::1"):
        # Ứng dụng chạy trên máy (như Claude Code) nhận mã qua máy chủ tạm ở localhost.
        host = f"Ứng dụng trên máy bạn ({host})"
    name = html.escape(client.client_name or "Ứng dụng không tên")
    scopes = " ".join(f"<code>{html.escape(s)}</code>" for s in scope.split())
    lead = f"<strong>{name}</strong> muốn đọc đồ thị code trong workspace của bạn."
    body = ("<ul class='points'><li class='yes'>Đọc tên file, lớp, hàm, lời gọi và số dòng</li>"
            "<li class='no'>Không đọc nội dung mã nguồn, không thay đổi dữ liệu</li></ul>"
            f"<dl class='meta'><dt>Quyền</dt><dd>{scopes}</dd>"
            f"<dt>Tài khoản</dt><dd>{html.escape(active.user.email)}</dd>"
            f"<dt>Chuyển về</dt><dd>{host}</dd></dl>"
            "<form method='post'>"
            "<label for='tenant'>Workspace</label>"
            f"<select id='tenant' name='tenant_id'>{options}</select>{hidden}"
            f"<input type='hidden' name='csrf' value='{_csrf(raw, params)}'>"
            "<div class='actions'>"
            "<button class='primary' name='decision' value='approve'>Đồng ý</button>"
            "<button class='secondary' name='decision' value='deny'>Từ chối</button>"
            "</div></form>")
    return _page("Kết nối Claude với Codebase Explorer", lead, body, state="asking")


@router.post("/authorize")
async def authorize_decision(request: Request) -> Response:
    _enabled()
    try:
        form = await _read_form(request)
    except OAuthError as exc:
        return _error_page(exc.description)
    params = {k: form[k] for k in AUTHORIZE_PARAMS if k in form}
    raw = request.cookies.get(COOKIE_NAME, "")
    ip = client_ip(request)

    def work() -> Response:
        with request.app.state.session_factory() as db:
            client, problem = _validate(db, params)
            if client is None:
                return _error_page(problem or "")
            if (err := _request_error(params)) is not None:
                return _error_redirect(params, err)
            active = resolve_session(db, raw, ip) if raw else None
            if active is None or not hmac.compare_digest(form.get("csrf", ""),
                                                         _csrf(raw, params)):
                return _error_page("Phiên đăng nhập đã đổi. Hãy thử kết nối lại từ Claude.")
            if form.get("decision") != "approve":
                return _error_redirect(params, OAuthError("access_denied",
                                                          "người dùng từ chối"))
            try:
                tenant_id = uuid.UUID(form.get("tenant_id", ""))
            except ValueError:
                return _error_page("Workspace không hợp lệ.")
            if active.user.must_change_password:
                # Người cầm mật khẩu tạm không được tạo trước token dùng được sau khi chủ thật
                # đổi mật khẩu.
                return _error_page("Hãy đổi mật khẩu tạm trên Codebase Explorer trước.")
            member = active_membership(db, tenant_id, active.user.id)
            if member is None:
                return _error_page("Bạn không thuộc workspace này.")
            try:
                enforce_workspace_access(db, member.tenant, active.user, active.session, now())
            except HTTPException as exc:
                return _error_page(f"Workspace chưa cho phép truy cập: {exc.detail}")
            try:
                require_mcp(limits_for(db, member.tenant))
            except PlanLimitError as exc:
                return _error_page(str(exc))
            code = store.create_code(
                db, client, user_id=active.user.id, tenant_id=tenant_id,
                scope=store.parse_scope(params.get("scope")),
                redirect_uri=params["redirect_uri"],
                code_challenge=params["code_challenge"], resource=params.get("resource"))
            db.commit()
            out = {"code": code, "iss": get_settings().mcp_issuer}
            if params.get("state"):
                out["state"] = params["state"]
            return _redirect(params["redirect_uri"], out)

    response: Response = await run_in_threadpool(work)
    for key, value in _HTML_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


# ---- token và thu hồi ---------------------------------------------------------------------


@router.post("/token")
async def token(request: Request) -> Response:
    _enabled()
    try:
        form = await _read_form(request)
    except OAuthError as exc:
        return _oauth_error(exc)

    def work() -> dict[str, Any]:
        with request.app.state.session_factory() as db:
            grant = form.get("grant_type")
            client_id = form.get("client_id", "")
            try:
                if store.get_client(db, client_id) is None:
                    raise OAuthError("invalid_client", "client_id không hợp lệ", 401)
                if grant == "authorization_code":
                    pair = store.exchange_code(
                        db, client_id=client_id, code=form.get("code", ""),
                        redirect_uri=form.get("redirect_uri"),
                        code_verifier=form.get("code_verifier"),
                        resource=form.get("resource"))
                elif grant == "refresh_token":
                    pair = store.refresh(db, client_id=client_id,
                                         refresh_token=form.get("refresh_token", ""),
                                         scope=form.get("scope"))
                else:
                    raise OAuthError("unsupported_grant_type", "grant_type không hỗ trợ")
            except OAuthError:
                # Lưu việc đánh dấu mã đã dùng hoặc thu hồi cả họ token trước khi báo lỗi.
                db.commit()
                raise
            db.commit()
            return {"access_token": pair.access_token, "token_type": "Bearer",
                    "expires_in": pair.expires_in, "refresh_token": pair.refresh_token,
                    "scope": pair.scope}

    try:
        result = await run_in_threadpool(work)
    except OAuthError as exc:
        return _oauth_error(exc)
    return JSONResponse(result, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


@router.post("/revoke")
async def revoke(request: Request) -> Response:
    _enabled()
    try:
        form = await _read_form(request)
    except OAuthError as exc:
        return _oauth_error(exc)

    def work() -> None:
        with request.app.state.session_factory() as db:
            store.revoke_token(db, form.get("token", ""))
            db.commit()

    await run_in_threadpool(work)
    return Response(status_code=status.HTTP_200_OK)
