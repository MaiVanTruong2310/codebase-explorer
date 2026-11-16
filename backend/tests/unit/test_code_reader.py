"""Đọc code theo dòng: chỉ trong gốc repo, không theo symlink, có giới hạn."""

import os
from pathlib import Path

import pytest

from explorer.analysis.discover.code_reader import read_lines
from explorer.core.errors import NotFoundError


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text("".join(f"line{i}\n" for i in range(1, 11)),
                                       encoding="utf-8")
    (tmp_path / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")
    return root


def test_slice_and_whole_file(repo: Path) -> None:
    part = read_lines(repo, "pkg/a.py", 3, 5)
    assert (part.start_line, part.end_line, part.text) == (3, 5, "line3\nline4\nline5")
    whole = read_lines(repo, "pkg/a.py")
    assert whole.end_line == 10 and not whole.truncated


def test_truncated(repo: Path) -> None:
    part = read_lines(repo, "pkg/a.py", 1, None, max_lines=4)
    assert part.truncated and part.end_line == 4


@pytest.mark.parametrize("rel", ["../secret.py", "pkg/../../secret.py", "/etc/passwd",
                                 "pkg/missing.py", "pkg"])
def test_outside_or_missing(repo: Path, rel: str) -> None:
    with pytest.raises(NotFoundError):
        read_lines(repo, rel)


def test_symlink_is_not_followed(repo: Path, tmp_path: Path) -> None:
    link = repo / "link.py"
    try:
        os.symlink(tmp_path / "secret.py", link)
    except OSError:
        pytest.skip("hệ điều hành không cho tạo symlink (Windows không có quyền)")
    with pytest.raises(NotFoundError):
        read_lines(repo, "link.py")
