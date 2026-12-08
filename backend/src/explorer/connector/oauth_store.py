"""Dữ liệu OAuth của MCP connector: client, mã uỷ quyền, token.

Theo yêu cầu của Claude với connector (claude.com/docs, "Authentication for connectors"):
public client (không secret), PKCE S256 bắt buộc, redirect `https://claude.ai/api/mcp/
auth_callback` cho ứng dụng Claude và loopback `localhost`/`127.0.0.1` ở mọi cổng cho Claude
Code, refresh token xoay vòng, refresh không hợp lệ trả `invalid_grant`.

Mã và token chỉ lưu SHA-256 (auth/tokens.py). Token chỉ cho biết "ai, workspace nào, scope
nào"; quyền thật (membership còn hiệu lực, gói, quyền repo) kiểm lại ở mỗi request trong
connector/principal.py.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import SplitResult, urlsplit

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..auth.policy import enforce_workspace_access
from ..auth.sessions import now, policy_max_hours
from ..auth.tokens import hash_token, new_token
from ..auth.workspaces import active_membership
from ..core.config import get_settings
from ..store.models import McpToken, OAuthClient, OAuthCode, Tenant, User

# Scope đọc đồ thị cơ bản (tìm kiếm, node, lân cận) và phân tích nâng cao (impact, tests,
# trace...). Scope không thay kiểm tra gói: gói chưa có tính năng thì tool vẫn báo lỗi gói.
SCOPE_GRAPH = "read:graph"
SCOPE_IMPACT = "read:impact"
SCOPES: tuple[str, ...] = (SCOPE_GRAPH, SCOPE_IMPACT)
# Claude thêm `offline_access` khi metadata có nó, để xin refresh token. Token ở đây luôn kèm
# refresh token nên scope này được nhận rồi bỏ qua.
OFFLINE_ACCESS = "offline_access"
DEFAULT_SCOPE = " ".join(SCOPES)

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "::1"})
MAX_REDIRECT_URIS = 10
MAX_URI_LENGTH = 2000
_VERIFIER = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_CHALLENGE = re.compile(r"^[A-Za-z0-9\-_]{43}$")


class OAuthError(Exception):
    """Lỗi theo RFC 6749 (`error` là mã chuẩn như invalid_grant), trả về client dạng JSON."""

    def __init__(self, error: str, description: str, status: int = 400) -> None:
        super().__init__(description)
        self.error = error
        self.description = description
        self.status = status


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    scope: str


# ---- client -------------------------------------------------------------------------------


def _split(uri: str) -> SplitResult | None:
    """`urlsplit` mà URI sai cú pháp (như `http://[bad]`, cổng không phải số) thành None thay
    vì ném ValueError (thành lỗi 500)."""
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 — đọc để kiểm cổng hợp lệ, cổng sai ném ValueError
    except ValueError:
        return None
    return parts


def _is_loopback(parts: SplitResult) -> bool:
    return parts.scheme == "http" and (parts.hostname or "") in LOOPBACK_HOSTS


def valid_redirect_uri(uri: str) -> bool:
    """Chỉ nhận https, hoặc http loopback (ứng dụng chạy trên máy người dùng, RFC 8252).
    Không có fragment (RFC 6749 mục 3.1.2)."""
    if not uri or len(uri) > MAX_URI_LENGTH:
        return False
    parts = _split(uri)
    if parts is None or parts.fragment or not parts.hostname:
        return False
    return parts.scheme == "https" or _is_loopback(parts)


def redirect_allowed(registered: list[str], given: str) -> bool:
    """Khớp chính xác, riêng loopback thì bỏ qua cổng (Claude Code dùng cổng tạm thay đổi
    theo phiên, RFC 8252 mục 7.3). `localhost` và `127.0.0.1` khớp như nhau theo cách Claude Code
    khai báo cả hai."""
    g = _split(given)
    if g is None or g.fragment:
        return False  # RFC 6749 mục 3.1.2: redirect URI không có fragment
    if given in registered:
        return True
    if not _is_loopback(g):
        return False
    for uri in registered:
        r = _split(uri)
        if r is not None and _is_loopback(r) and r.path == g.path and r.query == g.query:
            return True
    return False


def register_client(db: Session, redirect_uris: list[str], client_name: str | None) -> OAuthClient:
    """Dynamic Client Registration (RFC 7591), chỉ public client. Ném OAuthError với mã
    `invalid_redirect_uri` / `invalid_client_metadata` theo RFC 7591 mục 3.2.2."""
    if not redirect_uris or len(redirect_uris) > MAX_REDIRECT_URIS:
        raise OAuthError("invalid_redirect_uri",
                         f"cần từ 1 tới {MAX_REDIRECT_URIS} redirect_uris")
    bad = [u for u in redirect_uris if not isinstance(u, str) or not valid_redirect_uri(u)]
    if bad:
        raise OAuthError("invalid_redirect_uri",
                         "redirect_uri phải là https, hoặc http tới localhost/127.0.0.1")
    name = (client_name or "").strip()[:200] or None
    client = OAuthClient(client_id="cbx_" + secrets.token_urlsafe(24), client_name=name,
                         redirect_uris=list(dict.fromkeys(redirect_uris)))
    db.add(client)
    db.flush()
    return client


def get_client(db: Session, client_id: str) -> OAuthClient | None:
    if not client_id or len(client_id) > 64:
        return None
    return db.get(OAuthClient, client_id)


# ---- scope và PKCE ------------------------------------------------------------------------


def parse_scope(raw: str | None) -> str:
    """Scope yêu cầu thành chuỗi chuẩn (thứ tự cố định). Bỏ trống thì cấp mặc định; có scope
    lạ thì ném `invalid_scope`."""
    asked = [s for s in (raw or "").split() if s != OFFLINE_ACCESS]
    if not asked:
        return DEFAULT_SCOPE
    unknown = sorted(set(asked) - set(SCOPES))
    if unknown:
        raise OAuthError("invalid_scope", f"scope không hỗ trợ: {', '.join(unknown)}")
    return " ".join(s for s in SCOPES if s in asked)


def valid_challenge(challenge: str | None, method: str | None) -> bool:
    return method == "S256" and challenge is not None and bool(_CHALLENGE.match(challenge))


def pkce_matches(verifier: str, challenge: str) -> bool:
    """RFC 7636: BASE64URL(SHA256(verifier)) không padding phải bằng challenge."""
    if not _VERIFIER.match(verifier or ""):
        return False
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, challenge)


def resource_ok(resource: str | None) -> bool:
    """RFC 8707: client có gửi `resource` thì phải là chính MCP server này."""
    return resource is None or resource.rstrip("/") == get_settings().mcp_resource_url


# ---- mã uỷ quyền và token -----------------------------------------------------------------


def create_code(db: Session, client: OAuthClient, *, user_id: uuid.UUID, tenant_id: uuid.UUID,
                scope: str, redirect_uri: str, code_challenge: str,
                resource: str | None) -> str:
    raw, digest = new_token()
    t = now()
    db.add(OAuthCode(code_hash=digest, client_id=client.client_id, user_id=user_id,
                     tenant_id=tenant_id, scope=scope, redirect_uri=redirect_uri,
                     code_challenge=code_challenge, resource=resource, created_at=t,
                     expires_at=t + timedelta(minutes=get_settings().mcp_code_minutes)))
    db.flush()
    return raw


def _holder(db: Session, user_id: uuid.UUID, tenant_id: uuid.UUID, at: datetime) -> User | None:
    """Người được cấp token còn dùng được workspace không, kiểm như phiên web: tài khoản còn
    hoạt động và không phải đổi mật khẩu tạm, membership còn hiệu lực, chính sách Enterprise
    (hợp đồng, MFA). None nếu không. Kiểm lúc đổi mã và lúc refresh, không chỉ lúc gọi tool."""
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.must_change_password:
        return None
    current = active_membership(db, tenant_id, user_id)
    if current is None:
        return None
    try:
        enforce_workspace_access(db, current.tenant, user, None, at)
    except HTTPException:
        return None
    return user


def _deadline(db: Session, user: User, tenant_id: uuid.UUID, family_start: datetime,
              at: datetime) -> datetime:
    """Hạn của refresh token mới: `mcp_refresh_token_days` kể từ lúc refresh, nhưng không quá
    `session_max_hours` của công ty tính từ lúc cấp token đầu tiên của họ. Refresh không kéo
    dài tổng thời gian sống quá chính sách như phiên web."""
    end = at + timedelta(days=get_settings().mcp_refresh_token_days)
    hours = policy_max_hours(db, user, tenant_id)
    if hours is not None:
        end = min(end, family_start + timedelta(hours=hours))
    return end


def _issue(db: Session, *, client_id: str, user: User, tenant_id: uuid.UUID,
           scope: str, family_id: uuid.UUID | None, family_start: datetime,
           at: datetime) -> TokenPair:
    settings = get_settings()
    access, access_hash = new_token()
    refresh, refresh_hash = new_token()
    deadline = _deadline(db, user, tenant_id, family_start, at)
    access_end = min(at + timedelta(minutes=settings.mcp_access_token_minutes), deadline)
    db.add(McpToken(family_id=family_id or uuid.uuid4(), client_id=client_id, user_id=user.id,
                    tenant_id=tenant_id, scope=scope, access_hash=access_hash,
                    refresh_hash=refresh_hash, access_expires_at=access_end,
                    refresh_expires_at=deadline, created_at=at, family_created_at=family_start))
    db.flush()
    return TokenPair(access, refresh, max(1, int((access_end - at).total_seconds())), scope)


def exchange_code(db: Session, *, client_id: str, code: str, redirect_uri: str | None,
                  code_verifier: str | None, resource: str | None) -> TokenPair:
    """Đổi mã lấy token. Mọi lỗi của mã (sai, hết hạn, đã dùng, khác client, PKCE sai) đều là
    `invalid_grant`, không nói rõ lý do."""
    t = now()
    row = db.scalar(select(OAuthCode).where(OAuthCode.code_hash == hash_token(code or ""))
                    .with_for_update())
    if row is not None and row.client_id == client_id and row.used_at is not None:
        # Mã bị dùng lại: có thể đã lộ, thu hồi họ token đã cấp từ nó (RFC 6749 mục 4.1.2).
        if row.family_id is not None:
            revoke_family(db, row.family_id, t)
        raise OAuthError("invalid_grant", "mã uỷ quyền không hợp lệ hoặc đã hết hạn")
    if row is None or row.client_id != client_id or row.expires_at <= t:
        raise OAuthError("invalid_grant", "mã uỷ quyền không hợp lệ hoặc đã hết hạn")
    # Đánh dấu đã dùng trước khi kiểm tiếp, để mã bị đoán hay bị lộ không thử lại được.
    row.used_at = t
    if redirect_uri != row.redirect_uri or not pkce_matches(code_verifier or "",
                                                            row.code_challenge):
        db.flush()
        raise OAuthError("invalid_grant", "mã uỷ quyền không hợp lệ hoặc đã hết hạn")
    if resource is not None and not resource_ok(resource):
        db.flush()
        raise OAuthError("invalid_target", "resource không phải MCP server này")
    user = _holder(db, row.user_id, row.tenant_id, t)
    if user is None:
        db.flush()
        raise OAuthError("invalid_grant", "tài khoản không còn dùng được workspace này")
    _touch_client(db, client_id, t)
    row.family_id = uuid.uuid4()
    return _issue(db, client_id=client_id, user=user, tenant_id=row.tenant_id,
                  scope=row.scope, family_id=row.family_id, family_start=t, at=t)


def refresh(db: Session, *, client_id: str, refresh_token: str,
            scope: str | None = None) -> TokenPair:
    """Xoay vòng refresh token. Dùng lại refresh token đã thu hồi thì thu hồi cả họ."""
    t = now()
    row = db.scalar(select(McpToken)
                    .where(McpToken.refresh_hash == hash_token(refresh_token or ""))
                    .with_for_update())
    if row is None or row.client_id != client_id:
        raise OAuthError("invalid_grant", "refresh token không hợp lệ")
    if row.revoked_at is not None:
        revoke_family(db, row.family_id, t)
        raise OAuthError("invalid_grant", "refresh token đã bị thu hồi")
    if row.refresh_expires_at <= t:
        raise OAuthError("invalid_grant", "refresh token đã hết hạn")
    user = _holder(db, row.user_id, row.tenant_id, t)
    if user is None or _deadline(db, user, row.tenant_id, row.family_created_at, t) <= t:
        # Bị khoá, bị gỡ, phải đổi mật khẩu tạm, vướng chính sách, hoặc họ token đã sống quá
        # `session_max_hours`: thu hồi cả họ, Claude phải kết nối lại.
        revoke_family(db, row.family_id, t)
        raise OAuthError("invalid_grant", "tài khoản không còn dùng được workspace này")
    granted = row.scope
    # `offline_access` chỉ để xin refresh token, không phải quyền: bỏ qua khi so scope.
    asked_raw = [s for s in (scope or "").split() if s != OFFLINE_ACCESS]
    if asked_raw:
        asked = parse_scope(" ".join(asked_raw)).split()
        if not set(asked) <= set(granted.split()):
            raise OAuthError("invalid_scope", "không được xin rộng hơn scope đã cấp")
        granted = " ".join(asked)
    row.revoked_at = t
    _touch_client(db, client_id, t)
    return _issue(db, client_id=client_id, user=user, tenant_id=row.tenant_id,
                  scope=granted, family_id=row.family_id, family_start=row.family_created_at,
                  at=t)


def revoke_family(db: Session, family_id: uuid.UUID, at: datetime) -> None:
    db.execute(update(McpToken)
               .where(McpToken.family_id == family_id, McpToken.revoked_at.is_(None))
               .values(revoked_at=at))


def revoke_token(db: Session, token: str) -> None:
    """RFC 7009: access hoặc refresh token đều thu hồi cả họ. Token lạ thì im lặng."""
    digest = hash_token(token or "")
    row = db.scalar(select(McpToken).where((McpToken.access_hash == digest)
                                           | (McpToken.refresh_hash == digest)))
    if row is not None:
        revoke_family(db, row.family_id, now())


def resolve_access(db: Session, token: str, at: datetime) -> McpToken | None:
    """Access token còn hạn, chưa thu hồi; None nếu không. Không ghi gì: `last_used_at` chỉ
    cập nhật sau khi người gọi đã qua mọi kiểm tra quyền (`touch_access`)."""
    return db.scalar(select(McpToken).where(McpToken.access_hash == hash_token(token),
                                            McpToken.revoked_at.is_(None),
                                            McpToken.access_expires_at > at))


def touch_access(row: McpToken, at: datetime) -> bool:
    """Ghi `last_used_at` thưa (5 phút một lần) để không ghi DB ở mọi lần gọi tool. True nếu
    có thay đổi cần commit."""
    if row.last_used_at is not None and at - row.last_used_at <= timedelta(minutes=5):
        return False
    row.last_used_at = at
    return True


def family_expired(db: Session, user: User, row: McpToken, at: datetime) -> bool:
    """Họ token đã sống quá `session_max_hours` hiện hành của công ty chưa. Kiểm ở mỗi lần gọi
    tool, để siết chính sách thì access token đã cấp cũng hết hiệu lực ngay, không đợi refresh."""
    return _deadline(db, user, row.tenant_id, row.family_created_at, at) <= at


@dataclass(frozen=True)
class Grant:
    """Một kết nối MCP còn hiệu lực của người dùng (một họ token)."""

    family_id: uuid.UUID
    client_name: str | None
    tenant_id: uuid.UUID
    tenant_name: str
    scope: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime


def list_grants(db: Session, user_id: uuid.UUID, at: datetime) -> list[Grant]:
    """Các họ token còn dòng chưa thu hồi và refresh chưa hết hạn, mới nhất trước. Refresh
    xoay vòng thu hồi dòng cũ, nên mỗi họ còn đúng một dòng như vậy."""
    rows = db.execute(
        select(McpToken, OAuthClient.client_name, Tenant.name)
        .join(OAuthClient, OAuthClient.client_id == McpToken.client_id)
        .join(Tenant, Tenant.id == McpToken.tenant_id)
        .where(McpToken.user_id == user_id, McpToken.revoked_at.is_(None),
               McpToken.refresh_expires_at > at)
        .order_by(McpToken.family_created_at.desc())).all()
    return [Grant(family_id=t.family_id, client_name=name, tenant_id=t.tenant_id,
                  tenant_name=tenant, scope=t.scope, created_at=t.family_created_at,
                  last_used_at=t.last_used_at, expires_at=t.refresh_expires_at)
            for t, name, tenant in rows]


def revoke_user_family(db: Session, user_id: uuid.UUID, family_id: uuid.UUID,
                       at: datetime) -> uuid.UUID | None:
    """Thu hồi một họ token còn hiệu lực của chính người dùng, trả workspace của họ token đó
    (để ghi audit đúng workspace). None nếu không có, hoặc họ đó đã thu hồi rồi."""
    tenant_id = db.scalar(select(McpToken.tenant_id).where(McpToken.family_id == family_id,
                                                           McpToken.user_id == user_id,
                                                           McpToken.revoked_at.is_(None))
                          .limit(1).with_for_update())
    # FOR UPDATE: hai request thu hồi cùng họ token song song thì lượt sau chờ lượt trước
    # commit rồi không thấy dòng còn hiệu lực nữa (None), nên không ghi trùng nhật ký.
    if tenant_id is None:
        return None
    revoke_family(db, family_id, at)
    return tenant_id


STALE_CLIENT_DAYS = 90


def purge_stale(db: Session, at: datetime) -> None:
    """Dọn dữ liệu OAuth không còn dùng được, để DCR công khai không làm đầy bảng mãi:
    mã uỷ quyền hết hạn, token có refresh token đã hết hạn quá một ngày, và client không còn
    token nào mà lâu không dùng (hoặc đăng ký xong không bao giờ dùng, quá một ngày)."""
    day = timedelta(days=1)
    db.execute(delete(OAuthCode).where(OAuthCode.expires_at < at - day))
    db.execute(delete(McpToken).where(McpToken.refresh_expires_at < at - day))
    has_token = select(McpToken.client_id).where(McpToken.client_id == OAuthClient.client_id)
    # Client còn mã uỷ quyền chưa hết hạn (người dùng vừa bấm đồng ý, đang chờ đổi mã) thì giữ:
    # xoá client sẽ xoá dây chuyền cả mã đó và lượt kết nối thất bại.
    has_code = select(OAuthCode.client_id).where(OAuthCode.client_id == OAuthClient.client_id)
    db.execute(delete(OAuthClient).where(
        ~has_token.exists(), ~has_code.exists(),
        ((OAuthClient.last_used_at.is_(None) & (OAuthClient.created_at < at - day))
         | (OAuthClient.last_used_at < at - timedelta(days=STALE_CLIENT_DAYS)))))


def _touch_client(db: Session, client_id: str, at: datetime) -> None:
    db.execute(update(OAuthClient).where(OAuthClient.client_id == client_id)
               .values(last_used_at=at))
