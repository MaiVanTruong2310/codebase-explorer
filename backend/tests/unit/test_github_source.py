"""Lấy mã nguồn từ GitHub công khai: kiểm tra URL, giải nén an toàn, tải theo commit.

Không gọi mạng thật: dùng `httpx.MockTransport` giả lập GitHub.
"""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import httpx
import pytest

from explorer.analysis.discover.code_reader import slice_lines
from explorer.core.errors import NotFoundError
from explorer.github.contents import fetch_file
from explorer.github.tarball import (
    GitHubSourceError,
    fetch_snapshot,
    parse_github_url,
    safe_extract,
    validate_ref,
)

SHA = "a" * 40


@pytest.mark.parametrize("url", [
    "https://github.com/psf/requests",
    "https://github.com/psf/requests/",
    "https://github.com/psf/requests.git",
    "  https://github.com/psf/requests  ",
])
def test_parse_accepts_plain_repo_urls(url: str) -> None:
    repo = parse_github_url(url)
    assert (repo.owner, repo.name, repo.url) == ("psf", "requests",
                                                 "https://github.com/psf/requests")


@pytest.mark.parametrize("url", [
    "http://github.com/psf/requests",
    "https://user:token@github.com/psf/requests",
    "https://github.com:8443/psf/requests",
    "https://gitlab.com/psf/requests",
    "https://github.com/psf",
    "https://github.com/psf/requests/tree/main",
    "https://github.com/psf/requests?x=1",
    "https://github.com/../requests",
    "file:///etc/passwd",
])
def test_parse_rejects_other_urls(url: str) -> None:
    with pytest.raises(GitHubSourceError):
        parse_github_url(url)


def test_validate_ref() -> None:
    assert validate_ref("release/1.0") == "release/1.0"
    for bad in ("../main", "/main", "a b", "main;rm"):
        with pytest.raises(GitHubSourceError):
            validate_ref(bad)


def _tar(entries: list[tarfile.TarInfo], payloads: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for info in entries:
            data = payloads.get(info.name)
            if data is not None:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                tar.addfile(info)
    return buf.getvalue()


def _file(name: str) -> tarfile.TarInfo:
    return tarfile.TarInfo(name)


def _dir(name: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = tarfile.DIRTYPE
    return info


def _symlink(name: str, target: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = tarfile.SYMTYPE, target
    return info


def _repo_tar() -> bytes:
    return _tar([_dir("o-r-aaaaaaa"), _file("o-r-aaaaaaa/pkg/a.py")],
                {"o-r-aaaaaaa/pkg/a.py": b"def f():\n    return 1\n"})


def test_safe_extract_skips_traversal_and_links(tmp_path: Path) -> None:
    archive = tmp_path / "x.tar.gz"
    archive.write_bytes(_tar(
        [_dir("top"), _file("top/ok.py"), _file("../evil.py"), _file("/abs.py"),
         _file("top/../../evil2.py"), _symlink("top/link.py", "/etc/passwd")],
        {"top/ok.py": b"x = 1\n", "../evil.py": b"bad", "/abs.py": b"bad",
         "top/../../evil2.py": b"bad"}))
    root = safe_extract(archive, tmp_path / "out", 10_000)
    assert root == tmp_path / "out" / "top"
    assert (root / "ok.py").read_text() == "x = 1\n"
    assert not (root / "link.py").exists()
    assert not (tmp_path / "evil.py").exists() and not (tmp_path / "evil2.py").exists()


def test_safe_extract_limits_size(tmp_path: Path) -> None:
    archive = tmp_path / "x.tar.gz"
    archive.write_bytes(_tar([_file("big.py")], {"big.py": b"x" * 1000}))
    with pytest.raises(GitHubSourceError):
        safe_extract(archive, tmp_path / "out", 100)


def _github(tarball: bytes, seen: list[str]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if url == "https://api.github.com/repos/o/r":
            return httpx.Response(200, json={"default_branch": "main"})
        if url == "https://api.github.com/repos/o/r/commits/main":
            return httpx.Response(200, text=SHA)
        if url == f"https://codeload.github.com/o/r/tar.gz/{SHA}":
            return httpx.Response(200, content=tarball)
        if url == f"https://raw.githubusercontent.com/o/r/{SHA}/pkg/a.py":
            return httpx.Response(200, content=b"l1\nl2\nl3\n")
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_snapshot_uses_default_branch_and_cleans_up() -> None:
    seen: list[str] = []
    with (_github(_repo_tar(), seen) as client,
          fetch_snapshot("https://github.com/o/r", None, 1_000_000, client) as snap):
        root = snap.root
        assert snap.commit_sha == SHA
        assert (root / "pkg" / "a.py").is_file()
    assert not root.exists()
    assert seen[0] == "https://api.github.com/repos/o/r"


def test_fetch_snapshot_limits_download() -> None:
    with (_github(_repo_tar(), []) as client, pytest.raises(GitHubSourceError),
          fetch_snapshot("https://github.com/o/r", "main", 10, client)):
        pass


def test_fetch_snapshot_missing_repo() -> None:
    with (_github(_repo_tar(), []) as client,
          pytest.raises(GitHubSourceError, match="không tìm thấy"),
          fetch_snapshot("https://github.com/o/missing", None, 1_000_000, client)):
        pass


def test_fetch_file_by_commit() -> None:
    with _github(b"", []) as client:
        data = fetch_file("https://github.com/o/r", SHA, "pkg/a.py", client=client)
        assert slice_lines(data, "pkg/a.py", 2, 3).text == "l2\nl3"
        with pytest.raises(NotFoundError):
            fetch_file("https://github.com/o/r", SHA, "pkg/missing.py", client=client)
        with pytest.raises(NotFoundError):
            fetch_file("https://github.com/o/r", SHA, "../secret.py", client=client)
        with pytest.raises(NotFoundError):
            fetch_file("https://github.com/o/r", SHA, "pkg/a.py", max_bytes=2, client=client)


def test_safe_extract_limits_member_count(tmp_path: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Nhiều entry rỗng (dung lượng 0) vẫn bị chặn: kể cả entry bị bỏ qua cũng được đếm."""
    from explorer.github import tarball

    monkeypatch.setattr(tarball, "MAX_MEMBERS", 5)
    archive = tmp_path / "x.tar.gz"
    archive.write_bytes(_tar([_symlink(f"top/l{i}", "x") for i in range(6)], {}))
    with pytest.raises(GitHubSourceError, match="quá nhiều"):
        safe_extract(archive, tmp_path / "out", 10_000)


def test_resolve_commit_non_json_body_is_a_source_error() -> None:
    """GitHub trả 200 nhưng body không phải JSON: lỗi nguồn có thông điệp, không phải ValueError."""
    from explorer.github.tarball import GitHubRepo, resolve_commit

    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text="<html>không phải json</html>")))
    with pytest.raises(GitHubSourceError, match="không hợp lệ"):
        resolve_commit(client, GitHubRepo("o", "r"), None)
