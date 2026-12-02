"""Xác thực GitHub App: JWT của App, token của installation, liệt kê repo được cấp quyền.

Luồng (docs/design/github-private-repos-plan.md):

- JWT của App ký RS256 bằng khoá riêng, sống tối đa 10 phút, chỉ dùng để xin token của
  installation (`POST /app/installations/{id}/access_tokens`).
- Token của installation sống 1 giờ, chỉ giữ trong bộ nhớ tiến trình và xin lại trước khi
  hết hạn 5 phút. Không ghi token, JWT hay khoá vào DB hoặc log.
- `user_installations` dùng token của chính người dùng (luồng OAuth của App) để biết các
  installation người đó truy cập được. Đây là cách xác minh installation thuộc người dùng,
  thay cho việc tin `installation_id` trên URL quay về từ GitHub.

Thông điệp lỗi không chứa token và an toàn để trả cho người dùng.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx
import jwt
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..store.models import GitHubInstallation, Repo
from .tarball import GitHubSourceError

API_URL = "https://api.github.com"
_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "codebase-explorer"}
# Xin token mới khi token cũ còn dưới chừng này giây.
TOKEN_REFRESH_MARGIN = 300.0
# JWT của App: GitHub cho tối đa 10 phút; lùi `iat` 60 giây phòng lệch đồng hồ.
JWT_TTL = 540
JWT_BACKDATE = 60
PER_PAGE = 100
# Tối đa số trang khi liệt kê (100 mục mỗi trang), để một tài khoản rất lớn không làm treo
# request. Vượt thì kết quả bị cắt và báo `truncated`.
MAX_PAGES = 10


class GitHubAppError(GitHubSourceError):
    """Lỗi khi làm việc với GitHub App. Thông điệp an toàn để trả cho người dùng."""


class InstallationGoneError(GitHubAppError):
    """Installation đã bị gỡ hoặc tạm ngưng: không xin được token."""


class InstallationNotLinkedError(InstallationGoneError):
    """Workspace của repo không còn (hoặc đang tạm ngưng) kết nối với installation đã quét repo
    (admin đã ngắt kết nối GitHub). App vẫn có thể cài trên GitHub nên không xin token được
    thì cũng không có nghĩa là hết quyền: phải kiểm trong DB (`ensure_repo_access`)."""


@dataclass(frozen=True, slots=True)
class InstallationRepo:
    id: int
    owner: str
    name: str
    private: bool
    default_branch: str | None

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


@dataclass(frozen=True, slots=True)
class RepoListing:
    repos: list[InstallationRepo]
    truncated: bool


@dataclass(frozen=True, slots=True)
class UserInstallation:
    id: int
    account_id: int
    account_login: str
    account_type: str  # User | Organization
    suspended: bool


def normalize_pem(raw: str) -> str:
    """Biến môi trường thường không giữ được xuống dòng; nhận cả `\\n` viết dạng chữ."""
    return raw.replace("\\n", "\n").strip()


def _repo_from(data: Any) -> InstallationRepo | None:
    if not isinstance(data, dict):
        return None
    owner = data.get("owner")
    rid, name = data.get("id"), data.get("name")
    login = owner.get("login") if isinstance(owner, dict) else None
    if not (isinstance(rid, int) and isinstance(name, str) and isinstance(login, str)):
        return None
    branch = data.get("default_branch")
    return InstallationRepo(id=rid, owner=login, name=name, private=data.get("private") is True,
                            default_branch=branch if isinstance(branch, str) else None)


def _installation_from(data: Any) -> UserInstallation | None:
    if not isinstance(data, dict):
        return None
    account = data.get("account")
    iid = data.get("id")
    if not (isinstance(iid, int) and isinstance(account, dict)):
        return None
    aid, login = account.get("id"), account.get("login")
    if not (isinstance(aid, int) and isinstance(login, str)):
        return None
    return UserInstallation(id=iid, account_id=aid, account_login=login,
                            account_type=str(account.get("type") or ""),
                            suspended=data.get("suspended_at") is not None)


class GitHubApp:
    def __init__(self, app_id: str, private_key: str,
                 transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self._app_id = app_id
        self._key = normalize_pem(private_key)
        self._transport = transport
        self._clock = clock
        self._lock = threading.Lock()
        self._tokens: dict[int, tuple[str, float]] = {}

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=15.0, headers=_HEADERS)

    def app_jwt(self) -> str:
        now = int(self._clock())
        payload = {"iat": now - JWT_BACKDATE, "exp": now + JWT_TTL, "iss": self._app_id}
        try:
            return jwt.encode(payload, self._key, algorithm="RS256")
        except (ValueError, TypeError, jwt.PyJWTError) as exc:
            raise GitHubAppError("khoá riêng của GitHub App không hợp lệ") from exc

    def installation_token(self, installation_id: int) -> str:
        now = self._clock()
        with self._lock:
            hit = self._tokens.get(installation_id)
            if hit is not None and hit[1] - TOKEN_REFRESH_MARGIN > now:
                return hit[0]
        url = f"{API_URL}/app/installations/{installation_id}/access_tokens"
        try:
            with self._client() as http:
                res = http.post(url, headers={"Authorization": f"Bearer {self.app_jwt()}"})
            body = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise GitHubAppError("không kết nối được tới GitHub") from exc
        if res.status_code in (403, 404):
            self.forget(installation_id)
            raise InstallationGoneError("GitHub App đã bị gỡ hoặc tạm ngưng trên tài khoản này")
        # GitHub trả token ở trường `token` (không phải `access_token`), status 201.
        token = body.get("token") if isinstance(body, dict) else None
        if res.status_code != 201 or not isinstance(token, str) or not token:
            raise GitHubAppError(f"GitHub trả lỗi {res.status_code} khi xin quyền đọc repo")
        # Không phân tích `expires_at`: GitHub luôn cấp 1 giờ, tính theo đồng hồ của mình
        # cho chắc (sai lệch chỉ làm xin token sớm hơn).
        with self._lock:
            self._tokens[installation_id] = (token, now + 3600.0)
        return token

    def forget(self, installation_id: int) -> None:
        with self._lock:
            self._tokens.pop(installation_id, None)

    def _pages(self, url: str, token: str, key: str | None) -> Iterator[list[Any]]:
        """Từng trang kết quả. `key`: tên mảng trong body (None: body là mảng)."""
        with self._client() as http:
            for page in range(1, MAX_PAGES + 1):
                try:
                    res = http.get(url, params={"per_page": PER_PAGE, "page": page},
                                   headers={"Authorization": f"Bearer {token}"})
                    body = res.json()
                except (httpx.HTTPError, ValueError) as exc:
                    raise GitHubAppError("không kết nối được tới GitHub") from exc
                if res.status_code != 200:
                    raise GitHubAppError(f"GitHub trả lỗi {res.status_code} khi liệt kê")
                items = body.get(key) if key and isinstance(body, dict) else body
                if not isinstance(items, list):
                    raise GitHubAppError("GitHub trả dữ liệu lạ")
                yield items
                if len(items) < PER_PAGE:
                    return

    def list_repositories(self, installation_id: int) -> RepoListing:
        token = self.installation_token(installation_id)
        repos: list[InstallationRepo] = []
        pages = 0
        last_full = False
        for items in self._pages(f"{API_URL}/installation/repositories", token,
                                 "repositories"):
            pages += 1
            last_full = len(items) == PER_PAGE
            repos.extend(r for r in map(_repo_from, items) if r is not None)
        return RepoListing(repos, truncated=pages == MAX_PAGES and last_full)

    def find_repository(self, installation_id: int, owner: str,
                        name: str) -> InstallationRepo | None:
        """Repo `owner/name` nếu installation có quyền đọc; không có thì None."""
        token = self.installation_token(installation_id)
        try:
            with self._client() as http:
                res = http.get(f"{API_URL}/repos/{owner}/{name}",
                               headers={"Authorization": f"Bearer {token}"})
            body = res.json() if res.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise GitHubAppError("không kết nối được tới GitHub") from exc
        if res.status_code in (403, 404):
            return None
        if res.status_code != 200:
            raise GitHubAppError(f"GitHub trả lỗi {res.status_code} khi đọc repo")
        return _repo_from(body)

    def user_installations(self, user_token: str) -> list[UserInstallation]:
        """Các installation của App mà người có `user_token` truy cập được."""
        found: list[UserInstallation] = []
        for items in self._pages(f"{API_URL}/user/installations", user_token,
                                 "installations"):
            found.extend(i for i in map(_installation_from, items) if i is not None)
        return found


@lru_cache
def _cached_app(app_id: str, key: str) -> GitHubApp:
    return GitHubApp(app_id, key)


def get_github_app(settings: Settings | None = None) -> GitHubApp | None:
    """App dùng chung cho tiến trình (giữ cache token). None nếu chưa cấu hình. Test thay
    hàm này trong module (`monkeypatch.setattr(app_auth, "get_github_app", ...)`)."""
    s = settings or get_settings()
    if not s.github_app_enabled:
        return None
    return _cached_app(s.github_app_id, s.github_app_private_key.get_secret_value())


def ensure_repo_access(db: Session, repo: Repo) -> None:
    """Workspace của repo còn kết nối (và không tạm ngưng) installation đã gắn với repo.

    Gỡ kết nối chỉ xoá dòng `github_installations`, trong khi khoá riêng của App vẫn xin được
    token cho installation đó nếu App còn cài trên GitHub. Nên mọi nơi đọc nguồn repo private
    phải qua hàm này, kể cả khi dùng kết quả đã cache. Repo không dùng App thì không kiểm."""
    if repo.github_installation_id is None:
        return
    row = db.get(GitHubInstallation, (repo.tenant_id, repo.github_installation_id))
    if row is None or row.suspended_at is not None:
        raise InstallationNotLinkedError(
            "workspace đã ngắt kết nối GitHub (hoặc kết nối đang tạm ngưng); kết nối lại để "
            "đọc hoặc quét repo này")


def installation_token_for(repo: Repo) -> str | None:
    """Token đọc nguồn của `repo` mà KHÔNG kiểm workspace còn kết nối: người gọi phải đã gọi
    `ensure_repo_access` trong cùng request (dùng cho `check_upstream`, nơi kết quả được cache
    và không có session). Nơi khác dùng `token_for_repo`."""
    if repo.github_installation_id is None:
        return None
    app = get_github_app()
    if app is None:
        raise GitHubAppError("máy chủ chưa cấu hình GitHub App nên không đọc được repo này")
    return app.installation_token(repo.github_installation_id)


def token_for_repo(db: Session, repo: Repo) -> str | None:
    """Token để đọc nguồn của `repo`; None nếu repo đọc công khai không cần token.
    `InstallationNotLinkedError` khi workspace đã ngắt kết nối GitHub."""
    ensure_repo_access(db, repo)
    return installation_token_for(repo)
