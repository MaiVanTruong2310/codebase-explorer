"""Đọc một file của repo GitHub theo commit, để xem code khi repo không có thư mục cố định
trên máy chạy backend (ví dụ chạy trên ECS Fargate).

Repo công khai đọc qua raw.githubusercontent.com không token. Repo đọc qua GitHub App (có
`token`) đọc qua API contents với kiểu `application/vnd.github.raw`, vì raw.githubusercontent
không nhận token installation.

Đọc theo `commit_sha` của đồ thị hiện có, nên số dòng luôn khớp với lần quét. Không lưu
nội dung vào DB hay log.
"""

from __future__ import annotations

from urllib.parse import quote

import httpx

from ..analysis.discover.code_reader import safe_rel_path
from ..analysis.discover.limits import DEFAULT_MAX_FILE_BYTES
from ..core.errors import NotFoundError
from .tarball import (
    API_BASE,
    GitHubSourceError,
    auth_headers,
    check_response,
    make_client,
    parse_github_url,
)

RAW_BASE = "https://raw.githubusercontent.com"


def fetch_file(url: str, sha: str, rel_path: str, max_bytes: int = DEFAULT_MAX_FILE_BYTES,
               client: httpx.Client | None = None, token: str | None = None) -> bytes:
    """Nội dung `rel_path` tại commit `sha` của repo `url`. Không có hoặc quá lớn: 404."""
    repo = parse_github_url(url)
    rel = safe_rel_path(rel_path)
    quoted = "/".join(quote(part, safe="") for part in rel.parts)
    headers = auth_headers(token)
    if token:
        target = (f"{API_BASE}/repos/{repo.owner}/{repo.name}/contents/{quoted}"
                  f"?ref={quote(sha, safe='')}")
        headers["Accept"] = "application/vnd.github.raw"
    else:
        target = f"{RAW_BASE}/{repo.owner}/{repo.name}/{quote(sha, safe='')}/{quoted}"
    own_client = client is None
    http = client or make_client()
    try:
        with http.stream("GET", target, headers=headers) as resp:
            if resp.status_code == 404:
                raise NotFoundError("file")
            check_response(resp, "file", bool(token))
            data = bytearray()
            for chunk in resp.iter_bytes():
                data.extend(chunk)
                if len(data) > max_bytes:
                    raise NotFoundError("file")
            return bytes(data)
    except httpx.HTTPError as exc:
        raise GitHubSourceError("không kết nối được tới GitHub") from exc
    finally:
        if own_client:
            http.close()
