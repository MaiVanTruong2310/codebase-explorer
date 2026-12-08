"""Đăng nhập bằng GitHub (user authorization của GitHub App, luồng web OAuth + PKCE).

Dùng để xác minh danh tính: lấy id số, login và email đã xác minh. Không lưu token GitHub
(dùng xong bỏ). Chế độ `install` dùng thêm token đó, trong cùng request, để hỏi GitHub các
installation của App mà người dùng truy cập được (github/installations.py).
Không ghi `code`, token hay secret vào log.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from ..core.config import Settings, get_settings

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


def _state_key() -> bytes:
    """Khoá ký cookie state: `OAUTH_STATE_KEY` nếu đặt (bắt buộc khi chạy nhiều tiến trình),
    nếu không thì khoá ngẫu nhiên của tiến trình này. Cookie chỉ sống 10 phút nên khởi động
    lại chỉ làm hỏng các lượt đăng nhập đang dở."""
    configured = get_settings().oauth_state_key.get_secret_value()
    if configured:
        return hashlib.sha256(configured.encode()).digest()
    return _PROCESS_KEY


# Sinh ngay lúc nạp module (không khởi tạo lười): hai luồng gọi lần đầu cùng lúc không thể
# mỗi luồng sinh một khoá khác nhau.
_PROCESS_KEY: bytes = secrets.token_bytes(32)


def _sign(payload: bytes) -> str:
    mac = hmac.new(_state_key(), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


@dataclass(frozen=True, slots=True)
class OAuthState:
    """Lưu trong cookie HttpOnly ngắn hạn giữa bước start và callback.

    Cookie có chữ ký HMAC-SHA256 và hạn `exp` kiểm ở máy chủ: không ai ghép được state tự chọn
    (ví dụ đặt cookie từ subdomain khác với `mode="link"` để gắn tài khoản GitHub/Google của
    mình vào tài khoản nạn nhân). Chế độ `link` còn ghi `user`: tài khoản đã bắt đầu liên kết;
    callback chỉ liên kết vào đúng tài khoản đó."""

    state: str
    verifier: str
    mode: str = "login"
    invite: str | None = None
    # Chế độ `install`: workspace sẽ gắn installation, chốt lúc bắt đầu để đổi workspace giữa
    # chừng không làm gắn nhầm.
    tenant: str | None = None
    user: str | None = None
    expires: int = 0

    def encode(self) -> str:
        exp = self.expires or int(time.time()) + STATE_TTL_SECONDS
        data = {"s": self.state, "v": self.verifier, "m": self.mode, "i": self.invite,
                "t": self.tenant, "u": self.user, "x": exp}
        payload = base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
        return f"{payload}.{_sign(payload.encode())}"

    @classmethod
    def decode(cls, raw: str) -> OAuthState | None:
        payload, _, mac = raw.partition(".")
        # So dạng bytes: `compare_digest` với str không phải ASCII ném TypeError (thành 500).
        expected = _sign(payload.encode()).encode()
        if not payload or not mac or not hmac.compare_digest(mac.encode(), expected):
            return None
        try:
            data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            state, verifier, mode, invite = data["s"], data["v"], data["m"], data["i"]
            tenant, user, exp = data.get("t"), data.get("u"), data["x"]
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        if not (isinstance(state, str) and isinstance(verifier, str) and mode in MODES
                and (invite is None or isinstance(invite, str))
                and (tenant is None or isinstance(tenant, str))
                and (user is None or isinstance(user, str))
                and isinstance(exp, int) and exp > time.time()):
            return None
        return cls(state, verifier, mode, invite, tenant, user, exp)

    @classmethod
    def new(cls, mode: str, invite: str | None, tenant: str | None = None,
            user: str | None = None) -> OAuthState:
        return cls(secrets.token_urlsafe(24), secrets.token_urlsafe(48), mode, invite, tenant,
                   user, int(time.time()) + STATE_TTL_SECONDS)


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
