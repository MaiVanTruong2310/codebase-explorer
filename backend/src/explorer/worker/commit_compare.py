"""So sánh hai commit của một repo: lấy mã nguồn từng commit, dựng đồ thị trong bộ nhớ, rồi so
(`analysis/compare.py`). Không ghi đồ thị vào DB và không lưu mã nguồn: thư mục tạm bị xoá ngay
sau khi phân tích, kết quả chỉ gồm id node, tên, đường dẫn tương đối và số dòng.

Hai nguồn:

- GitHub (`compare_github`): tải tarball tại đúng SHA, như `scan_orchestrator`. Máy chủ chỉ chạy
  được cách này, vì nó không được thực thi lệnh `git` trong thư mục của người dùng (xem
  `analysis/discover/git_head.py`).
- Thư mục git cục bộ (`compare_local`): dùng `git archive`, chỉ cho công cụ dòng lệnh chạy trên
  máy của chính người dùng (kiểm tra thay đổi trước khi push). Máy chủ không gọi hàm này.

Chạy từ dòng lệnh, không cần DB:

    python -m explorer.worker.commit_compare THƯ_MỤC_REPO BASE HEAD [--json out.json]
    python -m explorer.worker.commit_compare THƯ_MỤC_REPO --push

`--push` so HEAD với nhánh upstream (`@{u}`): những gì sắp được đẩy lên.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from ..analysis import analyze
from ..analysis.compare import DEFAULT_DEPTH, Comparison, compare, empty_comparison
from ..analysis.discover import RepoTooLargeError, ScanLimits
from ..core.config import get_settings
from ..github.tarball import GitHubSourceError, fetch_snapshot, safe_extract

_SHA_FULL = re.compile(r"[0-9a-f]{40}")
_REV = re.compile(r"[A-Za-z0-9_./@{}^~-]{1,200}")
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_EXTRACT_FACTOR = 5


class CompareError(Exception):
    """Lỗi người dùng sửa được (commit không tồn tại, không phải repo git...)."""


def _git(repo: Path, *args: str) -> str:
    # `safe.directory` chỉ cho đúng thư mục người dùng chỉ định, không sửa cấu hình toàn cục.
    cmd = ["git", "-c", f"safe.directory={repo.resolve().as_posix()}", "-C", str(repo), *args]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              check=False, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CompareError("không chạy được git") from exc
    if done.returncode != 0:
        raise CompareError(done.stderr.strip().splitlines()[-1] if done.stderr.strip()
                           else "git báo lỗi")
    return done.stdout


def resolve_local(repo: Path, rev: str) -> str:
    """SHA đầy đủ của `rev` (tên nhánh, tag, `HEAD~3`, `@{u}`...) trong repo cục bộ."""
    if not _REV.fullmatch(rev) or rev.startswith("-"):
        raise CompareError(f"tham chiếu commit không hợp lệ: {rev}")
    return _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}").strip()


def export_local(repo: Path, sha: str, dest: Path) -> Path:
    """Giải nén cây file của commit `sha` vào `dest` (an toàn, có giới hạn dung lượng)."""
    if not _SHA_FULL.fullmatch(sha):
        raise CompareError("mã commit không hợp lệ")
    archive = dest / "source.tar.gz"
    _git(repo, "archive", "--format=tar.gz", "-o", str(archive), sha)
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise CompareError("repo quá lớn để so sánh")
    try:
        root = safe_extract(archive, dest / "src", MAX_ARCHIVE_BYTES * MAX_EXTRACT_FACTOR)
    except GitHubSourceError as exc:
        raise CompareError(str(exc)) from exc
    archive.unlink()
    return root


def compare_local(repo: Path, base: str, head: str, name: str | None = None,
                  limits: ScanLimits | None = None,
                  depth: int = DEFAULT_DEPTH) -> tuple[str, str, Comparison]:
    """(SHA gốc, SHA mới, kết quả) khi so hai commit của thư mục git cục bộ."""
    base_sha, head_sha = resolve_local(repo, base), resolve_local(repo, head)
    if base_sha == head_sha:
        return base_sha, head_sha, empty_comparison(depth)
    graphs = []
    for sha in (base_sha, head_sha):
        with tempfile.TemporaryDirectory(prefix="explorer-compare-") as tmp:
            root = export_local(repo, sha, Path(tmp))
            graphs.append(analyze(root, name or repo.resolve().name, limits))
    return base_sha, head_sha, compare(graphs[0], graphs[1], depth)


def compare_github(url: str, base_sha: str, head_sha: str, token: str | None = None,
                   name: str = "repo", limits: ScanLimits | None = None,
                   depth: int = DEFAULT_DEPTH) -> Comparison:
    """So hai commit của repo GitHub bằng tarball tại từng SHA (repo private cần `token`)."""
    if base_sha == head_sha:
        return empty_comparison(depth)
    max_bytes = get_settings().github_max_tarball_bytes
    graphs = []
    for sha in (base_sha, head_sha):
        with fetch_snapshot(url, sha, max_bytes, token=token) as snap:
            graphs.append(analyze(snap.root, name, limits))
    return compare(graphs[0], graphs[1], depth)


# ---- dòng lệnh ----------------------------------------------------------------------------


def to_dict(base: str, head: str, result: Comparison) -> dict[str, object]:
    return {"base": base, "head": head, "counts": result.counts, "truncated": result.truncated,
            "depth": result.depth, "changed_truncated": result.changed_truncated,
            "changed": [asdict(c) for c in result.changed],
            "impacted": [asdict(i) for i in result.impacted],
            "limitations": list(result.limitations)}


def _print(base: str, head: str, r: Comparison, limit: int) -> None:
    c = r.counts
    print(f"{base[:10]}..{head[:10]}: thêm {c['added']}, sửa {c['modified']}, xoá "
          f"{c['removed']} node; ảnh hưởng {c['impacted']} node "
          f"({c['impacted_tests']} bài test); {c['module_level_files']} file chỉ đổi ở cấp module")
    sub_changes = [x for x in r.changed if x.kind != "file"]
    print(f"\nHàm, method, class bị đổi ({len(sub_changes)}):")
    for x in sub_changes[:limit]:
        print(f"  {x.change:<8} {x.node_id}")
    if len(sub_changes) > limit:
        print(f"  ... và {len(sub_changes) - limit} node nữa")
    print(f"\nNơi bị ảnh hưởng, gần nhất trước (độ sâu tối đa {r.depth}):")
    for item in r.impacted[:limit]:
        tag = " [test]" if item.is_test else ""
        print(f"  {item.distance}  {item.node_id}{tag}")
    if r.truncated or len(r.impacted) > limit:
        print(f"  ... tổng {c['impacted']} node (chỉ liệt kê {min(limit, len(r.impacted))})")
    print("\nGiới hạn:")
    for text in r.limitations:
        print(f"  - {text}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m explorer.worker.commit_compare",
                                 description="So sánh hai commit của một repo git cục bộ.")
    ap.add_argument("repo", type=Path, help="thư mục repo git")
    ap.add_argument("base", nargs="?", help="commit gốc (nhánh, tag, SHA, HEAD~3...)")
    ap.add_argument("head", nargs="?", default="HEAD", help="commit mới (mặc định HEAD)")
    ap.add_argument("--push", action="store_true", help="so HEAD với upstream (@{u})")
    ap.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    ap.add_argument("--limit", type=int, default=25, help="số dòng tối đa mỗi danh sách")
    ap.add_argument("--json", type=Path, metavar="FILE", help="ghi kết quả ra file JSON")
    args = ap.parse_args(argv)
    base = "@{u}" if args.push else args.base
    if base is None:
        ap.error("cần BASE, hoặc dùng --push")
    try:
        base_sha, head_sha, result = compare_local(args.repo, base, args.head,
                                                   depth=args.depth)
    except (CompareError, NotADirectoryError, RepoTooLargeError, ValueError) as exc:
        print(f"lỗi: {exc}", file=sys.stderr)
        return 1
    _print(base_sha, head_sha, result, args.limit)
    if args.json:
        args.json.write_text(json.dumps(to_dict(base_sha, head_sha, result),
                                        ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n-> {args.json}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
