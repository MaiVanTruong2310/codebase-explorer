"""Tải mã nguồn một repo GitHub theo commit vào thư mục tạm để quét.

- Không có token: chỉ đọc được repo công khai, chịu giới hạn 60 request/giờ/IP của API không
  xác thực.
- Có token của installation GitHub App (github/app_auth.py): đọc được repo private mà App được
  cấp quyền. Tarball lấy qua API (`/repos/{o}/{r}/tarball/{sha}`), GitHub chuyển hướng sang
  codeload với URL tạm có chữ ký; httpx bỏ header `Authorization` khi chuyển sang host khác,
  nên token không bị gửi đi nơi khác. Không ghi token vào log hay thông điệp lỗi.

An toàn khi giải nén:
- chỉ giải nén file và thư mục thường; bỏ symlink, hardlink, thiết bị;
- bỏ entry có đường dẫn tuyệt đối hoặc chứa `..` (zip-slip), và dùng thêm `filter="data"`
  của `tarfile` (Python 3.12) làm lớp chặn thứ hai;
- giới hạn dung lượng tải về, tổng dung lượng sau giải nén và số entry (chặn tar bomb);
- thư mục tạm bị xoá khi ra khỏi `fetch_snapshot`, kể cả khi lỗi.
"""

from __future__ import annotations

import re
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit

import httpx

API_BASE = "https://api.github.com"
CODELOAD_BASE = "https://codeload.github.com"
USER_AGENT = "codebase-explorer"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# Tỷ lệ tối đa giữa dung lượng sau giải nén và dung lượng tarball cho phép.
MAX_EXPANSION = 10
# Số entry tối đa trong tarball. Tar chứa hàng triệu entry rỗng vẫn qua được giới hạn dung
# lượng nhưng làm cạn inode/RAM; tính cả entry bị bỏ qua vì vẫn tốn công đọc.
MAX_MEMBERS = 200_000

_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_REF = re.compile(r"[A-Za-z0-9_./-]{1,200}")
_SHA = re.compile(r"[0-9a-f]{40}")


class GitHubSourceError(Exception):
    """Lỗi lấy mã nguồn từ GitHub. Thông điệp an toàn để trả cho người dùng."""


@dataclass(frozen=True, slots=True)
class GitHubRepo:
    owner: str
    name: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


@dataclass(frozen=True, slots=True)
class Snapshot:
    root: Path  # thư mục gốc của mã nguồn đã giải nén
    commit_sha: str


def parse_github_url(url: str) -> GitHubRepo:
    """Nhận `https://github.com/<owner>/<repo>` (có thể kèm `/` hoặc `.git` ở cuối).

    Từ chối URL có thông tin đăng nhập (`user:token@`), cổng, query, host khác github.com,
    để không vô tình nhận và lưu token người dùng dán vào.
    """
    parts = urlsplit(url.strip())
    if (parts.scheme != "https" or parts.hostname != "github.com" or parts.username
            or parts.password or parts.port or parts.query or parts.fragment):
        raise GitHubSourceError("chỉ nhận URL dạng https://github.com/<owner>/<repo>")
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) != 2:
        raise GitHubSourceError("chỉ nhận URL dạng https://github.com/<owner>/<repo>")
    owner, name = segments
    name = name.removesuffix(".git")
    for value in (owner, name):
        if not _NAME.fullmatch(value) or value in {".", ".."}:
            raise GitHubSourceError("tên owner hoặc repo không hợp lệ")
    return GitHubRepo(owner, name)


def validate_ref(ref: str) -> str:
    """Nhánh hoặc tag: chỉ ký tự an toàn, không có `..`."""
    if not _REF.fullmatch(ref) or ".." in ref or ref.startswith("/"):
        raise GitHubSourceError("tên nhánh hoặc tag không hợp lệ")
    return ref


def make_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=True,
                        headers={"User-Agent": USER_AGENT})


def auth_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def check_response(resp: httpx.Response, what: str, authed: bool = False) -> None:
    """Đổi mã lỗi HTTP của GitHub thành `GitHubSourceError` có thông điệp dễ hiểu."""
    if resp.status_code == 404:
        hint = ("GitHub App không còn quyền đọc repo này" if authed
                else "repo phải công khai, hoặc kết nối GitHub để đọc repo private")
        raise GitHubSourceError(f"không tìm thấy {what} ({hint})")
    if resp.status_code in (403, 429):
        raise GitHubSourceError("GitHub đang giới hạn tốc độ, thử lại sau")
    if resp.status_code >= 400:
        raise GitHubSourceError(f"GitHub trả lỗi {resp.status_code} khi lấy {what}")


def resolve_commit(client: httpx.Client, repo: GitHubRepo, ref: str | None,
                   token: str | None = None) -> str:
    """Mã commit của `ref` (None: nhánh mặc định của repo). `ref` đã là mã commit đầy đủ thì
    trả luôn, khỏi tốn một lượt gọi API (giới hạn 60 lượt/giờ khi không xác thực)."""
    if ref is not None and _SHA.fullmatch(ref):
        return ref
    base = f"{API_BASE}/repos/{repo.owner}/{repo.name}"
    auth = auth_headers(token)
    if ref is None:
        resp = client.get(base, headers={"Accept": "application/vnd.github+json", **auth})
        check_response(resp, "repo", bool(token))
        try:
            default = resp.json().get("default_branch")
        except (ValueError, AttributeError):  # 200 nhưng body không phải JSON object
            raise GitHubSourceError("GitHub trả dữ liệu không hợp lệ") from None
        if not isinstance(default, str):
            raise GitHubSourceError("không đọc được nhánh mặc định của repo")
        ref = default
    resp = client.get(f"{base}/commits/{quote(validate_ref(ref), safe='')}",
                      headers={"Accept": "application/vnd.github.sha", **auth})
    check_response(resp, "nhánh hoặc tag", bool(token))
    sha = resp.text.strip()
    if not _SHA.fullmatch(sha):
        raise GitHubSourceError("GitHub trả mã commit không hợp lệ")
    return sha


def download_tarball(client: httpx.Client, repo: GitHubRepo, sha: str, dest: Path,
                     max_bytes: int, token: str | None = None) -> None:
    """Tải tarball của commit `sha` vào file `dest`, dừng nếu vượt `max_bytes`."""
    if token:
        url = f"{API_BASE}/repos/{repo.owner}/{repo.name}/tarball/{sha}"
    else:
        url = f"{CODELOAD_BASE}/{repo.owner}/{repo.name}/tar.gz/{sha}"
    with client.stream("GET", url, headers=auth_headers(token)) as resp:
        check_response(resp, "mã nguồn", bool(token))
        total = 0
        with dest.open("wb") as out:
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise GitHubSourceError("repo quá lớn để tải về")
                out.write(chunk)


def safe_extract(archive: Path, target: Path, max_extracted_bytes: int) -> Path:
    """Giải nén an toàn `archive` vào `target`; trả thư mục gốc của mã nguồn.

    Tarball của GitHub có đúng một thư mục cấp cao nhất (`<owner>-<repo>-<sha7>/`); nếu
    vậy trả thư mục đó, nếu không trả `target`.
    """
    target.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members: list[tarfile.TarInfo] = []
            total = 0
            for count, member in enumerate(tar, start=1):
                if count > MAX_MEMBERS:
                    raise GitHubSourceError("repo có quá nhiều file")
                if not (member.isfile() or member.isdir()):
                    continue
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts:
                    continue
                total += member.size
                if total > max_extracted_bytes:
                    raise GitHubSourceError("repo quá lớn sau khi giải nén")
                members.append(member)
            tar.extractall(target, members=members, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise GitHubSourceError("không giải nén được mã nguồn") from exc
    entries = list(target.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return target


@contextmanager
def fetch_snapshot(url: str, ref: str | None, max_bytes: int,
                   client: httpx.Client | None = None,
                   token: str | None = None) -> Iterator[Snapshot]:
    """Tải mã nguồn của `url` tại `ref` vào thư mục tạm; xoá thư mục khi ra khỏi khối.
    `token`: token installation của GitHub App, cho repo private."""
    repo = parse_github_url(url)
    own_client = client is None
    http = client or make_client()
    try:
        with tempfile.TemporaryDirectory(prefix="explorer-scan-") as tmp:
            work = Path(tmp)
            try:
                sha = resolve_commit(http, repo, ref, token)
                archive = work / "source.tar.gz"
                download_tarball(http, repo, sha, archive, max_bytes, token)
            except httpx.HTTPError as exc:
                raise GitHubSourceError("không kết nối được tới GitHub") from exc
            root = safe_extract(archive, work / "src", max_bytes * MAX_EXPANSION)
            archive.unlink()
            yield Snapshot(root, sha)
    finally:
        if own_client:
            http.close()
