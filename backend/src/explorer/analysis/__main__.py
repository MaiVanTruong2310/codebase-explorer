"""Chạy thử đường ống phân tích trên một thư mục, chưa cần cơ sở dữ liệu.

    python -m explorer.analysis THƯ_MỤC [--json out.json]

JSON chỉ chứa tên, số dòng, đường dẫn tương đối, không chứa code.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import analyze
from .discover import RepoTooLargeError


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m explorer.analysis",
                                 description="Phân tích một repo (Python, Java) thành đồ thị.")
    ap.add_argument("path", type=Path, help="thư mục repo")
    ap.add_argument("--json", type=Path, metavar="FILE", help="ghi đồ thị ra file JSON")
    args = ap.parse_args(argv)

    start = time.perf_counter()
    try:
        graph = analyze(args.path)
    except (NotADirectoryError, RepoTooLargeError) as exc:
        print(f"lỗi: {exc}", file=sys.stderr)
        return 1
    elapsed = time.perf_counter() - start

    s = graph.stats
    total = sum(s["files_by_language"].values())
    print(f"{graph.repo}: {total} file trong {elapsed:.2f}s, "
          f"theo ngôn ngữ: {s['files_by_language']}")
    print(f"  node: {s['nodes']}")
    print(f"  lời gọi: {s['calls']} (ambiguous > {s['max_ambiguous_candidates']} "
          f"ứng viên thành ref, không vẽ cạnh: {s['refs']})")
    print(f"    theo via: {s['calls_by_via']}")
    print(f"    theo reason: {s['calls_by_reason']}")
    print(f"  cạnh: {s['edges']}, CALLS theo độ tin cậy: {s['call_edges_by_confidence']}")
    print(f"  file lỗi parse: {len(s['parse_error_files'])}, bỏ qua vì lớn: "
          f"{len(s['skipped_large_files'])}, symlink: {len(s['skipped_symlinks'])}, "
          f"không đọc được: {len(s['unreadable_files'])}")
    if args.json:
        args.json.write_text(json.dumps(graph.to_dict(), ensure_ascii=False, indent=1),
                             encoding="utf-8")
        print(f"  -> {args.json}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    sys.exit(main())
