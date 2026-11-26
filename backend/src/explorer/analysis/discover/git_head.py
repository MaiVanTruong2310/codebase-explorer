"""Đọc commit đang checkout của một thư mục repo, để ghi đồ thị được dựng từ commit nào.

Đọc thẳng các file trong `.git` thay vì chạy lệnh `git`: không phụ thuộc git đã cài, không
vướng kiểm tra quyền sở hữu thư mục (`safe.directory`), và không thực thi gì trong repo của
người dùng. Chỉ trả về mã commit, không đọc nội dung nào khác.

Ý tưởng gắn commit vào mọi kết quả lấy từ `commitSha` của Graphify (xem
docs/reference-graphify.md).
"""

from __future__ import annotations

import re
from pathlib import Path

_SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
_MAX_BYTES = 1_000_000  # packed-refs của repo rất lớn; không đọc quá mức này


def _read(path: Path) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > _MAX_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _git_dirs(root: Path) -> tuple[Path, Path] | None:
    """(thư mục git của checkout này, thư mục git chung chứa refs). Khác nhau với worktree."""
    dot_git = root / ".git"
    if dot_git.is_dir():
        return dot_git, dot_git
    pointer = _read(dot_git)  # worktree hoặc submodule: file chứa `gitdir: <đường dẫn>`
    if pointer is None or not pointer.startswith("gitdir:"):
        return None
    git_dir = (root / pointer[len("gitdir:"):].strip()).resolve()
    if not git_dir.is_dir():
        return None
    common = _read(git_dir / "commondir")
    return git_dir, (git_dir / common.strip()).resolve() if common else git_dir


def read_head_commit(root: Path) -> str | None:
    """Mã commit của HEAD, hoặc None nếu thư mục không nằm trong repo git hay không đọc được.

    Thư mục được quét có thể là thư mục con của repo (`backend/` trong một monorepo), nên
    tìm `.git` ở thư mục đó rồi lần lượt các thư mục cha, như git vẫn làm."""
    root = root.resolve()
    dirs = next((d for folder in (root, *root.parents) if (d := _git_dirs(folder))), None)
    if dirs is None:
        return None
    git_dir, common_dir = dirs
    head = (_read(git_dir / "HEAD") or "").strip()
    if _SHA.fullmatch(head):
        return head  # detached HEAD
    if not head.startswith("ref:"):
        return None
    ref = head[len("ref:"):].strip()
    if ".." in ref.split("/") or not ref.startswith("refs/"):
        return None
    for base in (git_dir, common_dir):
        value = (_read(base / ref) or "").strip()
        if _SHA.fullmatch(value):
            return value
    for line in (_read(common_dir / "packed-refs") or "").splitlines():
        sha, _, name = line.partition(" ")
        if name.strip() == ref and _SHA.fullmatch(sha):
            return sha
    return None
