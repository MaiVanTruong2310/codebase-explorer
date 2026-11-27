"""Đăng nhập bằng Google (OAuth 2.0 Authorization Code + PKCE, OpenID Connect).

Chỉ dùng để xác minh danh tính: lấy `sub` (id cố định), email đã xác minh và tên qua
endpoint userinfo. Không lưu token Google. Không ghi `code`, token hay secret vào log.
Dùng chung `OAuthState` (cookie state + verifier) với đăng nhập GitHub.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from ..core.config import Settings
from .github import OAuthState, code_challenge

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SCOPES = "openid email profile"


class GoogleAuthError(Exception):
    """Google từ chối, trả dữ liệu lạ, hoặc không gọi được. Thông điệp không chứa token."""


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    id: str  # `sub` của tài khoản Google
    login: str  # email, để hiển thị
    name: str
    verified_emails: tuple[str, ...]  # rỗng nếu Google báo email chưa xác minh


class GoogleOAuth:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._client_id = settings.google_client_id
        self._secret = settings.google_client_secret
        self._redirect = settings.google_redirect_url
        self._transport = transport

    def authorize_url(self, st: OAuthState) -> str:
        query = {"client_id": self._client_id, "redirect_uri": self._redirect,
                 "response_type": "code", "scope": SCOPES, "state": st.state,
                 "code_challenge": code_challenge(st.verifier),
                 "code_challenge_method": "S256", "prompt": "select_account"}
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=10.0)

    def exchange_code(self, code: str, verifier: str) -> str:
        data = {"client_id": self._client_id, "client_secret": self._secret.get_secret_value(),
                "code": code, "code_verifier": verifier, "grant_type": "authorization_code",
                "redirect_uri": self._redirect}
        try:
            with self._client() as http:
                res = http.post(TOKEN_URL, data=data, headers={"Accept": "application/json"})
            body = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise GoogleAuthError("không đổi được mã xác thực Google") from exc
        token = body.get("access_token") if isinstance(body, dict) else None
        if res.status_code != 200 or not isinstance(token, str) or not token:
            raise GoogleAuthError("Google từ chối mã xác thực")
        return token

    def fetch_identity(self, token: str) -> GoogleIdentity:
        try:
            with self._client() as http:
                res = http.get(USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
            info = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise GoogleAuthError("không đọc được thông tin tài khoản Google") from exc
        if res.status_code != 200 or not isinstance(info, dict) or not info.get("sub"):
            raise GoogleAuthError("Google không trả thông tin tài khoản")
        email = info.get("email")
        address = email.strip().lower() if isinstance(email, str) else ""
        verified = (address,) if address and info.get("email_verified") is True else ()
        name = info.get("name")
        return GoogleIdentity(id=str(info["sub"]), login=address,
                              name=name if isinstance(name, str) else "",
                              verified_emails=verified)
