"""Chấm độ chính xác cạnh gọi hàm bằng nhãn thủ công (làm sau, không thuộc core).

Xem ACCURACY.md để biết quy tắc gán nhãn.

    python accuracy.py sample [--repo TÊN] [-n 50] [--seed 1234] [--stratify]
    python accuracy.py score [CSV ...]
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path

from measure import BASE, add_targets, check_repo_names, targets
from tsspike.analyze import analyze_repo
from tsspike.resolve import AMBIGUOUS, EXTERNAL, KINDS, RESOLVED, UNRESOLVED

LABEL_COLUMNS = ["file", "line", "caller", "call_text", "prediction", "kind", "via", "label"]
# dynamic: lời gọi qua tham số/callback, không thể chấm đúng sai bằng phân tích tĩnh.
LABEL_VALUES = ("ok", "wrong", "skip", "dynamic")


def _pick(items: list[int], kinds: list[str], n: int, rng: random.Random,
          stratify: bool) -> list[int]:
    if not stratify:
        return sorted(rng.sample(items, min(n, len(items))))
    per_kind = max(1, n // len(KINDS))
    picked: list[int] = []
    for kind in KINDS:
        pool = [i for i in items if kinds[i] == kind]
        picked.extend(rng.sample(pool, min(per_kind, len(pool))))
    return sorted(picked)


def cmd_sample(args: argparse.Namespace) -> int:
    args.results_dir.mkdir(parents=True, exist_ok=True)
    for name, path, _ in targets(args):
        out = args.results_dir / f"{name}-labels.csv"
        if out.exists() and not args.force:
            print(f"[bỏ qua] {out.name} đã tồn tại (có thể đã gán nhãn). Dùng --force để ghi đè.")
            continue
        analysis = analyze_repo(path, name, keep_call_text=True, trace_memory=False)
        rows = analysis.resolutions
        rng = random.Random(f"{args.seed}:{name}")
        idx = _pick(list(range(len(rows))), [r.kind for _, _, r in rows], args.n, rng,
                    args.stratify)
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(LABEL_COLUMNS)
            for i in idx:
                fr, call, res = rows[i]
                writer.writerow([fr.rel_path, call.line, call.caller_id, call.text or "",
                                 res.prediction(), res.kind, res.via, ""])
        print(f"[sample] {name}: {len(idx)} lời gọi -> {out.name}")
    print("Điền cột `label`: ok / wrong / skip / dynamic. Xem ACCURACY.md để biết quy tắc.")
    return 0


def _accuracy(c: Counter[str]) -> str:
    judged = c["ok"] + c["wrong"]
    return f"{100 * c['ok'] / judged:.1f}%" if judged else "–"


def cmd_score(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.csv] or sorted(args.results_dir.glob("*-labels.csv"))
    if not paths:
        print("Không có file *-labels.csv nào.")
        return 1
    by_kind: dict[str, Counter[str]] = {k: Counter() for k in KINDS}
    by_via: dict[str, Counter[str]] = {}
    total: Counter[str] = Counter()
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                label = (row.get("label") or "").strip().lower()
                label = label if label in LABEL_VALUES else "unlabeled"
                kind = row.get("kind") or ""
                by_kind.setdefault(kind, Counter())[label] += 1
                by_via.setdefault(f"{kind}/{row.get('via', '')}", Counter())[label] += 1
                total[label] += 1

    def line(name: str, c: Counter[str]) -> str:
        return (f"{name:<34} {c['ok']:>5} {c['wrong']:>6} {c['skip']:>5} {c['dynamic']:>8} "
                f"{c['unlabeled']:>9} {_accuracy(c):>9}")

    header = (f"{'loại':<34} {'ok':>5} {'wrong':>6} {'skip':>5} {'dynamic':>8} "
              f"{'chưa_gán':>9} {'chính_xác':>9}")
    print(f"Đã đọc {len(paths)} file: {', '.join(p.name for p in paths)}")
    print(header)
    print("-" * len(header))
    for kind in (RESOLVED, AMBIGUOUS, UNRESOLVED, EXTERNAL):
        print(line(kind, by_kind[kind]))
    print("-" * len(header))
    print(line("tổng", total))
    print("\nTheo đường resolve (kind/via):")
    for key in sorted(by_via):
        print(line(key, by_via[key]))
    print("\nĐộ chính xác = ok / (ok + wrong); skip, dynamic và chưa gán không tính.")
    print("dynamic = lời gọi qua tham số/callback; số lượng cho biết phần phân tích tĩnh không chấm được.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Chấm độ chính xác cạnh gọi hàm (nhãn thủ công).")
    ap.add_argument("--repos-dir", type=Path, default=BASE / "repos",
                    help="thư mục chứa repo (mặc định: repos/ cạnh measure.py)")
    ap.add_argument("--results-dir", type=Path, default=BASE / "results")
    sub = ap.add_subparsers(dest="command", required=True)

    p_sample = sub.add_parser("sample", help="lấy mẫu lời gọi để gán nhãn thủ công")
    add_targets(p_sample)
    p_sample.add_argument("-n", type=int, default=50, help="số lời gọi mỗi repo (mặc định 50)")
    p_sample.add_argument("--seed", type=int, default=1234)
    p_sample.add_argument("--stratify", action="store_true",
                          help="chia đều n cho 4 loại resolved/ambiguous/unresolved/external")
    p_sample.add_argument("--force", action="store_true", help="ghi đè CSV đã có")
    p_sample.set_defaults(func=cmd_sample)

    p_score = sub.add_parser("score", help="tính độ chính xác từ CSV đã gán nhãn")
    p_score.add_argument("csv", nargs="*", help="mặc định: results/*-labels.csv")
    p_score.set_defaults(func=cmd_score)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    check_repo_names(args)
    return int(args.func(args))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    sys.exit(main())
