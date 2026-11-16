"""Spike tuần 1: đo tree-sitter trên repo Python thật.

Chuẩn duy nhất: mỗi repo test là một thư mục con `repos/<tên>/`.

    python measure.py fetch                 # tùy chọn: điền repos/ từ manifest
    python measure.py run [--repo TÊN | --repo-path THƯ_MỤC]

Chấm độ chính xác (sample, score) nằm riêng trong accuracy.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tsspike.analyze import DEFAULT_MAX_FILE_BYTES, analyze_repo
from tsspike.report import write_json, write_summaries
from tsspike.sources import (
    fetch,
    git_commit,
    list_repos,
    load_manifest,
    public_repo_names,
    valid_name,
)

BASE = Path(__file__).resolve().parent


def targets(args: argparse.Namespace) -> list[tuple[str, Path, str]]:
    """Danh sách (tên, thư mục, nguồn) cần xử lý. Nguồn là "repos" hoặc "repo-path"."""
    if args.repo_path:
        path = Path(args.repo_path).expanduser().resolve()
        if not path.is_dir():
            raise SystemExit(f"--repo-path không phải thư mục: {args.repo_path}")
        return [(path.name, path, "repo-path")]
    repos = list_repos(args.repos_dir)
    if args.repo:
        repos = [p for p in repos if p.name in set(args.repo)]
        missing = set(args.repo) - {p.name for p in repos}
        if missing:
            raise SystemExit(f"không có trong {args.repos_dir}: {', '.join(sorted(missing))}")
    if not repos:
        raise SystemExit(f"{args.repos_dir} chưa có repo nào. Chạy `fetch` hoặc tự thả repo vào.")
    return [(p.name, p, "repos") for p in repos]


def add_targets(p: argparse.ArgumentParser) -> None:
    g = p.add_mutually_exclusive_group()
    g.add_argument("--repo", action="append", metavar="TÊN",
                   help="chỉ xử lý repos/<TÊN> (lặp lại được)")
    g.add_argument("--repo-path", metavar="THƯ_MỤC",
                   help="chạy tạm trên một thư mục bất kỳ (không vào summary-public)")


def check_repo_names(args: argparse.Namespace) -> None:
    bad = [r for r in getattr(args, "repo", None) or [] if not valid_name(r)]
    if bad:
        raise SystemExit(f"tên repo không hợp lệ: {', '.join(bad)}")


def cmd_fetch(args: argparse.Namespace) -> int:
    entries = load_manifest(args.manifest) + load_manifest(args.local_manifest)
    if args.repo:
        entries = [e for e in entries if e.name in set(args.repo)]
    if not entries:
        print("Manifest không có mục nào.")
        return 0
    failures = fetch(entries, args.repos_dir)
    return 1 if failures else 0


def cmd_run(args: argparse.Namespace) -> int:
    for name, path, source in targets(args):
        print(f"[run] {name} ...", flush=True)
        analysis = analyze_repo(path, name, trace_memory=not args.no_tracemalloc,
                                max_file_bytes=args.max_file_bytes)
        m = analysis.metrics
        m["source"] = source
        m["commit"] = git_commit(path)
        out = write_json(args.results_dir, m)
        p, e, c = m["performance"], m["errors"], m["call_edges"]["rates_pct"]
        print(f"      {m['scale']['python_files']} file .py, parse {p['parse_total_s']}s "
              f"(p95 {p['parse_p95_ms']}ms), tổng {p['wall_total_s']}s, "
              f"lỗi {e['files_with_error']} file; resolved {c['resolved']}%, "
              f"ambiguous {c['ambiguous']}%, unresolved {c['unresolved_internal']}%, "
              f"external {c['external']}%")
        print(f"      -> results/{out.name}")
    summary, public = write_summaries(args.results_dir, public_repo_names(args.manifest))
    print(f"[run] đã cập nhật {summary.name} và {public.name}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Spike tuần 1: đo tree-sitter trên repo Python.")
    ap.add_argument("--repos-dir", type=Path, default=BASE / "repos",
                    help="thư mục chứa repo (mặc định: repos/ cạnh measure.py)")
    ap.add_argument("--results-dir", type=Path, default=BASE / "results")
    ap.add_argument("--manifest", type=Path, default=BASE / "repos.manifest.json")
    ap.add_argument("--local-manifest", type=Path, default=BASE / "repos.local.json")
    sub = ap.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="điền repos/ từ repos.manifest.json và repos.local.json")
    p_fetch.add_argument("--repo", action="append", metavar="TÊN")
    p_fetch.set_defaults(func=cmd_fetch)

    p_run = sub.add_parser("run", help="đo và ghi results/")
    add_targets(p_run)
    p_run.add_argument("--no-tracemalloc", action="store_true",
                       help="tắt tracemalloc để đo thời gian sạch hơn")
    p_run.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES,
                       help="bỏ qua file .py lớn hơn ngưỡng này")
    p_run.set_defaults(func=cmd_run)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    check_repo_names(args)
    return int(args.func(args))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    sys.exit(main())
