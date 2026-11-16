"""Nguồn repo: manifest, lệnh fetch, tìm repo trong `repos/` và duyệt file.

Chuẩn duy nhất: mỗi repo test là một thư mục con `repos/<tên>/`. `fetch` chỉ là tiện
ích điền thư mục đó; ai cũng có thể tự clone/copy/giải nén repo vào đây.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKIP_DIRS = frozenset({".git", "venv", ".venv", "node_modules", "__pycache__",
                       "site-packages", "build", "dist"})
COPY_SKIP = (".git", "venv", ".venv", "node_modules", "__pycache__")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_USERINFO_RE = re.compile(r"(?<=://)[^/@\s]+@")


@dataclass(slots=True)
class ManifestEntry:
    name: str
    url: str | None
    path: str | None
    commit: str | None
    optional: bool
    source_file: Path


def redact(text: str) -> str:
    """Che phần user:token@ trong URL trước khi in."""
    return _USERINFO_RE.sub("***@", text)


def valid_name(name: str) -> bool:
    return bool(_NAME_RE.match(name)) and name not in (".", "..")


def load_manifest(path: Path) -> list[ManifestEntry]:
    if not path.is_file():
        return []
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("repos", []) if isinstance(raw, dict) else raw
    entries: list[ManifestEntry] = []
    for item in items:
        name = str(item.get("name", ""))
        if not valid_name(name):
            raise ValueError(f"{path.name}: tên repo không hợp lệ: {name!r}")
        url, local = item.get("url"), item.get("path")
        if bool(url) == bool(local):
            raise ValueError(f"{path.name}: mục {name!r} phải có đúng một trong url hoặc path")
        entries.append(ManifestEntry(name, url, local, item.get("commit") or None,
                                     bool(item.get("optional", False)), path))
    return entries


def public_repo_names(manifest_path: Path) -> set[str]:
    return {e.name for e in load_manifest(manifest_path) if e.url}


def _force_remove(func: Any, path: str, _exc: BaseException) -> None:
    # Trên Windows, file trong .git thường là read-only.
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_tree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onexc=_force_remove)


def _git(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"  # không bao giờ hỏi mật khẩu; dùng SSH/credential helper sẵn có
    env.setdefault("GCM_INTERACTIVE", "never")
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)


def _clone(entry: ManifestEntry, dest: Path) -> None:
    assert entry.url
    res = _git(["clone", "--depth", "1", "--quiet", entry.url, str(dest)])
    if res.returncode != 0:
        raise RuntimeError(redact(res.stderr.strip()) or "git clone thất bại")
    if not entry.commit:
        return
    head = _git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
    if head == entry.commit:
        return
    res = _git(["fetch", "--depth", "1", "--quiet", "origin", entry.commit], cwd=dest)
    if res.returncode != 0:
        raise RuntimeError(f"không lấy được commit {entry.commit}: {redact(res.stderr.strip())}")
    res = _git(["checkout", "--quiet", "--detach", entry.commit], cwd=dest)
    if res.returncode != 0:
        raise RuntimeError(f"không checkout được {entry.commit}: {redact(res.stderr.strip())}")


def _copy(entry: ManifestEntry, dest: Path) -> None:
    assert entry.path
    src = Path(entry.path).expanduser()
    if not src.is_absolute():
        src = (entry.source_file.parent / src).resolve()
    if not src.is_dir():
        raise FileNotFoundError(f"không thấy thư mục nguồn của {entry.name!r}")
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*COPY_SKIP), symlinks=True)


def fetch(entries: list[ManifestEntry], repos_dir: Path) -> int:
    """Điền `repos/`. Trả về số mục lỗi (không tính mục optional)."""
    repos_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for entry in entries:
        dest = repos_dir / entry.name
        if dest.exists():
            print(f"[bỏ qua] {entry.name}: đã có trong repos/")
            continue
        tmp = repos_dir / f".tmp-{entry.name}"
        remove_tree(tmp)
        try:
            if entry.url:
                print(f"[clone ] {entry.name} <- {redact(entry.url)}"
                      + (f" @ {entry.commit[:12]}" if entry.commit else ""))
                _clone(entry, tmp)
            else:
                print(f"[copy  ] {entry.name} <- (path trong {entry.source_file.name})")
                _copy(entry, tmp)
            tmp.rename(dest)
            print(f"[xong  ] {entry.name}")
        except (OSError, RuntimeError, ValueError) as exc:
            remove_tree(tmp)
            if entry.optional:
                print(f"[bỏ qua] {entry.name} (optional): {redact(str(exc))}")
            else:
                failures += 1
                print(f"[lỗi   ] {entry.name}: {redact(str(exc))}")
    return failures


def list_repos(repos_dir: Path) -> list[Path]:
    if not repos_dir.is_dir():
        return []
    return sorted(p for p in repos_dir.iterdir() if p.is_dir() and not p.name.startswith("."))


@dataclass(slots=True)
class FileListing:
    python_files: list[Path]
    other_files: int
    other_extensions: dict[str, int]


def walk_repo(root: Path) -> FileListing:
    """Duyệt repo, bỏ qua thư mục trong SKIP_DIRS. Không đi theo symlink thư mục."""
    py: list[Path] = []
    other = 0
    exts: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            if fname.endswith(".py"):
                py.append(Path(dirpath) / fname)
            else:
                other += 1
                ext = Path(fname).suffix.lower() or "(không đuôi)"
                exts[ext] = exts.get(ext, 0) + 1
    return FileListing(py, other, exts)


def git_commit(repo: Path) -> str | None:
    if not (repo / ".git").exists() or shutil.which("git") is None:
        return None
    res = _git(["rev-parse", "HEAD"], cwd=repo)
    return res.stdout.strip() if res.returncode == 0 else None
