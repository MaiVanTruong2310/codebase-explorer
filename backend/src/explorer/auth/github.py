"""Đăng nhập bằng GitHub (user authorization của GitHub App, luồng web OAuth + PKCE).

Dùng để xác minh danh tính: lấy id số, login và email đã xác minh. Không lưu token GitHub
(dùng xong bỏ). Chế độ `install` dùng thêm token đó, trong cùng request, để hỏi GitHub các
installation của App mà người dùng truy cập được (github/installations.py).
Không ghi `code`, token hay secret vào log.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from ..core.config import Settings

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API_URL = "https://api.github.com"
_API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

STATE_COOKIE = "cbx_oauth"
STATE_TTL_SECONDS = 600
MODES = ("login", "link", "install")


class GitHubAuthError(Exception):
    """GitHub từ chối, trả dữ liệu lạ, hoặc không gọi được. Thông điệp không chứa token."""


@dataclass(frozen=True, slots=True)
class GitHubIdentity:
    id: str  # id số của tài khoản GitHub, dạng chuỗi
    login: str
    name: str
    verified_emails: tuple[str, ...]  # chữ thường; email chính đứng đầu nếu đã xác minh


@dataclass(frozen=True, slots=True)
class OAuthState:
    """Lưu trong cookie HttpOnly ngắn hạn giữa bước start và callback."""

    state: str
    verifier: str
    mode: str = "login"
    invite: str | None = None
    # Chế độ `install`: workspace sẽ gắn installation, chốt lúc bắt đầu để đổi workspace giữa
    # chừng không làm gắn nhầm.
    tenant: str | None = None

    def encode(self) -> str:
        data = {"s": self.state, "v": self.verifier, "m": self.mode, "i": self.invite,
                "t": self.tenant}
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode()

    @classmethod
    def decode(cls, raw: str) -> OAuthState | None:
        try:
            data = json.loads(base64.urlsafe_b64decode(raw.encode()))
            state, verifier, mode, invite = data["s"], data["v"], data["m"], data["i"]
            tenant = data.get("t")
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        if not (isinstance(state, str) and isinstance(verifier, str) and mode in MODES
                and (invite is None or isinstance(invite, str))
                and (tenant is None or isinstance(tenant, str))):
            return None
        return cls(state, verifier, mode, invite, tenant)

    @classmethod
    def new(cls, mode: str, invite: str | None, tenant: str | None = None) -> OAuthState:
        return cls(secrets.token_urlsafe(24), secrets.token_urlsafe(48), mode, invite, tenant)


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class GitHubOAuth:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._client_id = settings.github_client_id
        self._secret = settings.github_client_secret
        self._redirect = settings.github_redirect_url
        self._transport = transport

    def authorize_url(self, st: OAuthState) -> str:
        query = {"client_id": self._client_id, "redirect_uri": self._redirect,
                 "state": st.state, "code_challenge": code_challenge(st.verifier),
                 "code_challenge_method": "S256", "allow_signup": "true"}
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=10.0)

    def exchange_code(self, code: str, verifier: str) -> str:
        data = {"client_id": self._client_id, "client_secret": self._secret.get_secret_value(),
                "code": code, "redirect_uri": self._redirect, "code_verifier": verifier}
        try:
            with self._client() as http:
                res = http.post(TOKEN_URL, data=data, headers={"Accept": "application/json"})
            body = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise GitHubAuthError("không đổi được mã xác thực GitHub") from exc
        token = body.get("access_token") if isinstance(body, dict) else None
        if res.status_code != 200 or not isinstance(token, str) or not token:
            raise GitHubAuthError("GitHub từ chối mã xác thực")
        return token

    def fetch_identity(self, token: str) -> GitHubIdentity:
        headers = {**_API_HEADERS, "Authorization": f"Bearer {token}"}
        try:
            with self._client() as http:
                user_res = http.get(f"{API_URL}/user", headers=headers)
                emails_res = http.get(f"{API_URL}/user/emails", headers=headers)
            user = user_res.json()
            emails = emails_res.json() if emails_res.status_code == 200 else []
        except (httpx.HTTPError, ValueError) as exc:
            raise GitHubAuthError("không đọc được thông tin tài khoản GitHub") from exc
        if user_res.status_code != 200 or not isinstance(user, dict) or "id" not in user:
            raise GitHubAuthError("GitHub không trả thông tin tài khoản")
        verified: list[str] = []
        for e in emails if isinstance(emails, list) else []:
            if isinstance(e, dict) and e.get("verified") is True and isinstance(e.get("email"),
                                                                                 str):
                address = e["email"].strip().lower()
                if e.get("primary") is True:
                    verified.insert(0, address)
                else:
                    verified.append(address)
        return GitHubIdentity(id=str(user["id"]), login=str(user.get("login") or ""),
                              name=str(user.get("name") or user.get("login") or ""),
                              verified_emails=tuple(dict.fromkeys(verified)))
