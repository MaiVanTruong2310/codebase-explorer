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
from urllib.parse import urlsplit

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..auth.sessions import now
from ..auth.tokens import hash_token, new_token
from ..core.config import get_settings
from ..store.models import McpToken, OAuthClient, OAuthCode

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


def _is_loopback(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "http" and (parts.hostname or "") in LOOPBACK_HOSTS


def valid_redirect_uri(uri: str) -> bool:
    """Chỉ nhận https, hoặc http loopback (ứng dụng chạy trên máy người dùng, RFC 8252).
    Không có fragment (RFC 6749 mục 3.1.2)."""
    if not uri or len(uri) > MAX_URI_LENGTH:
        return False
    parts = urlsplit(uri)
    if parts.fragment or not parts.hostname:
        return False
    return parts.scheme == "https" or _is_loopback(uri)


def redirect_allowed(registered: list[str], given: str) -> bool:
    """Khớp chính xác, riêng loopback thì bỏ qua cổng (Claude Code dùng cổng tạm thay đổi
    theo phiên, RFC 8252 mục 7.3). `localhost` và `127.0.0.1` khớp như nhau theo cách Claude Code
    khai báo cả hai."""
    if given in registered:
        return True
    if not _is_loopback(given):
        return False
    g = urlsplit(given)
    for uri in registered:
        if not _is_loopback(uri):
            continue
        r = urlsplit(uri)
        if r.path == g.path and r.query == g.query:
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


def _issue(db: Session, *, client_id: str, user_id: uuid.UUID, tenant_id: uuid.UUID,
           scope: str, family_id: uuid.UUID | None, at: datetime) -> TokenPair:
    settings = get_settings()
    access, access_hash = new_token()
    refresh, refresh_hash = new_token()
    ttl = timedelta(minutes=settings.mcp_access_token_minutes)
    db.add(McpToken(family_id=family_id or uuid.uuid4(), client_id=client_id, user_id=user_id,
                    tenant_id=tenant_id, scope=scope, access_hash=access_hash,
                    refresh_hash=refresh_hash, access_expires_at=at + ttl,
                    refresh_expires_at=at + timedelta(days=settings.mcp_refresh_token_days),
                    created_at=at))
    db.flush()
    return TokenPair(access, refresh, int(ttl.total_seconds()), scope)


def exchange_code(db: Session, *, client_id: str, code: str, redirect_uri: str | None,
                  code_verifier: str | None, resource: str | None) -> TokenPair:
    """Đổi mã lấy token. Mọi lỗi của mã (sai, hết hạn, đã dùng, khác client, PKCE sai) đều là
    `invalid_grant`, không nói rõ lý do."""
    t = now()
    row = db.scalar(select(OAuthCode).where(OAuthCode.code_hash == hash_token(code or ""))
                    .with_for_update())
    if (row is None or row.client_id != client_id or row.used_at is not None
            or row.expires_at <= t):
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
    _touch_client(db, client_id, t)
    return _issue(db, client_id=client_id, user_id=row.user_id, tenant_id=row.tenant_id,
                  scope=row.scope, family_id=None, at=t)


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
    granted = row.scope
    if scope:
        asked = parse_scope(scope).split()
        if not set(asked) <= set(granted.split()):
            raise OAuthError("invalid_scope", "không được xin rộng hơn scope đã cấp")
        granted = " ".join(asked)
    row.revoked_at = t
    _touch_client(db, client_id, t)
    return _issue(db, client_id=client_id, user_id=row.user_id, tenant_id=row.tenant_id,
                  scope=granted, family_id=row.family_id, at=t)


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


def resolve_access(db: Session, token: str) -> McpToken | None:
    """Access token còn hạn, chưa thu hồi; None nếu không."""
    t = now()
    row = db.scalar(select(McpToken).where(McpToken.access_hash == hash_token(token),
                                           McpToken.revoked_at.is_(None),
                                           McpToken.access_expires_at > t))
    if row is not None and (row.last_used_at is None
                            or t - row.last_used_at > timedelta(minutes=5)):
        row.last_used_at = t  # ghi thưa để không ghi DB ở mọi lần gọi tool
        db.commit()
    return row


def _touch_client(db: Session, client_id: str, at: datetime) -> None:
    db.execute(update(OAuthClient).where(OAuthClient.client_id == client_id)
               .values(last_used_at=at))
