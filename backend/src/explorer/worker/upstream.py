"""Phát hiện repo có bản mới (commit mới) so với đồ thị đang có.

- Repo GitHub: hỏi GitHub commit hiện tại của nhánh đã chọn (`source_ref`, hoặc `HEAD` là
  nhánh mặc định). Repo công khai gọi API không xác thực, chỉ 60 lượt mỗi giờ cho mỗi IP và mọi
  workspace dùng chung IP của máy chủ; repo đọc qua GitHub App dùng token của installation.
  Kết quả được giữ `TTL_SECONDS` giây cho mỗi repo và chỉ hỏi khi có người mở repo. Webhook
  "có push mới" làm sau.
- Thư mục cục bộ: đọc commit HEAD trong `.git` (analysis/discover/git_head.py). Thư mục
  không phải repo git thì không biết có bản mới hay không (`latest = None`).

Không biết (`latest = None`) khác với "không có bản mới": người gọi tự quyết định cách xử lý.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ..analysis.discover.git_head import read_head_commit
from ..github import app_auth
from ..github.tarball import GitHubSourceError, make_client, parse_github_url, resolve_commit
from ..store.models import Repo

TTL_SECONDS = 300.0


@dataclass(frozen=True, slots=True)
class Upstream:
    source: str  # github | local
    latest: str | None  # commit mới nhất của nguồn; None: không biết
    checked_at: datetime
    error: str | None = None


def check_upstream(repo: Repo) -> Upstream:
    now = datetime.now(UTC)
    if repo.source_url:
        try:
            token = app_auth.installation_token_for(repo)
            with make_client() as client:
                sha = resolve_commit(client, parse_github_url(repo.source_url),
                                     repo.source_ref or "HEAD", token)
        except GitHubSourceError as exc:  # gồm GitHubAppError (installation hỏng, hết quyền)
            return Upstream("github", None, now, str(exc))
        except httpx.HTTPError as exc:
            # Mất mạng, hết thời gian chờ, GitHub trả 5xx: "không biết" chứ không phải 500 cho
            # người đang mở repo. Chỉ ghi loại lỗi, không ghi URL (có thể kèm token).
            return Upstream("github", None, now, f"không hỏi được GitHub ({type(exc).__name__})")
        return Upstream("github", sha, now)
    if repo.source_path:
        return Upstream("local", read_head_commit(Path(repo.source_path)), now)
    return Upstream("local", None, now, "repo chưa có nguồn")


Checker = Callable[[Repo], Upstream]


# Trần số repo giữ trong bộ đệm: mục hết hạn không tự biến mất nên không có trần thì bộ nhớ
# tăng theo số repo từng được hỏi trong suốt đời tiến trình.
MAX_ITEMS = 5_000


class UpstreamCache:
    """Kết quả `check_upstream` của từng repo trong bộ nhớ của tiến trình, giữ `ttl` giây,
    tối đa `max_items` repo. Test thay `checker` để không gọi GitHub thật."""

    def __init__(self, checker: Checker = check_upstream, ttl: float = TTL_SECONDS,
                 max_items: int = MAX_ITEMS) -> None:
        self.checker = checker
        self._ttl = ttl
        self._max_items = max_items
        self._lock = threading.Lock()
        self._items: dict[uuid.UUID, tuple[float, Upstream]] = {}

    def get(self, repo: Repo, *, force: bool = False) -> Upstream:
        now = time.monotonic()
        with self._lock:
            hit = self._items.get(repo.id)
            if hit is not None and not force and now < hit[0]:
                return hit[1]
        value = self.checker(repo)
        with self._lock:
            self._items[repo.id] = (now + self._ttl, value)
            if len(self._items) > self._max_items:
                self._prune(now)
        return value

    def _prune(self, now: float) -> None:
        """Bỏ mục hết hạn; vẫn quá trần thì bỏ các mục hết hạn sớm nhất. Gọi khi giữ khoá."""
        self._items = {k: v for k, v in self._items.items() if v[0] > now}
        if len(self._items) > self._max_items:
            keep = sorted(self._items.items(), key=lambda kv: kv[1][0])[-self._max_items:]
            self._items = dict(keep)

    def forget(self, repo_id: uuid.UUID) -> None:
        with self._lock:
            self._items.pop(repo_id, None)
