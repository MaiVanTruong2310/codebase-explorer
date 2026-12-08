"""Danh sách commit gần đây của một nhánh GitHub, để chọn hai commit đem so sánh.

Chỉ giữ mã commit, dòng đầu của thông điệp, tên tác giả và thời điểm; không lấy email, diff hay
nội dung file. Repo công khai gọi API không xác thực (60 lượt/giờ/IP dùng chung), repo private
dùng token của installation.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from .tarball import (
    API_BASE,
    GitHubRepo,
    GitHubSourceError,
    auth_headers,
    check_response,
    validate_ref,
)

MAX_COMMITS = 100


@dataclass(frozen=True, slots=True)
class CommitInfo:
    sha: str
    title: str
    author: str | None
    committed_at: str | None


def _obj(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def list_commits(client: httpx.Client, repo: GitHubRepo, ref: str | None, limit: int = 30,
                 token: str | None = None) -> list[CommitInfo]:
    """`limit` commit mới nhất của `ref` (None: nhánh mặc định), mới nhất trước."""
    params: dict[str, str | int] = {"per_page": max(1, min(limit, MAX_COMMITS))}
    if ref:
        params["sha"] = validate_ref(ref)
    resp = client.get(f"{API_BASE}/repos/{repo.owner}/{repo.name}/commits", params=params,
                      headers={"Accept": "application/vnd.github+json", **auth_headers(token)})
    check_response(resp, "danh sách commit", bool(token))
    try:
        rows = resp.json()
    except ValueError:
        raise GitHubSourceError("GitHub trả dữ liệu không hợp lệ") from None
    if not isinstance(rows, list):
        raise GitHubSourceError("GitHub trả dữ liệu không hợp lệ")
    out: list[CommitInfo] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("sha"), str):
            continue
        commit = _obj(row.get("commit"))
        author = _obj(commit.get("author"))
        message = commit.get("message")
        title = message.splitlines()[0][:200] if isinstance(message, str) and message else ""
        name, when = author.get("name"), author.get("date")
        out.append(CommitInfo(row["sha"], title, name if isinstance(name, str) else None,
                              when if isinstance(when, str) else None))
    return out
