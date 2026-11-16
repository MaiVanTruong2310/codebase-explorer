"""Chạy đo trên một repo: quy mô, hiệu năng, lỗi parse, trích xuất, cạnh gọi hàm."""

from __future__ import annotations

import time
import tracemalloc
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .extract import FileResult, extract, new_parser
from .resolve import KINDS, Resolution, resolve_all
from .sources import walk_repo

try:  # psutil không bắt buộc
    import psutil
except ImportError:  # pragma: no cover - tùy môi trường
    psutil = None

DEFAULT_MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ERROR_FILES = 20
TOP_N = 20


@dataclass(slots=True)
class RepoAnalysis:
    metrics: dict[str, Any]
    files: list[FileResult]
    resolutions: list[tuple[FileResult, Any, Resolution]]


def percentile(sorted_values: list[float], q: float) -> float:
    """Percentile kiểu nearest-rank trên danh sách đã sắp xếp."""
    if not sorted_values:
        return 0.0
    rank = max(1, min(len(sorted_values), round(q / 100 * len(sorted_values) + 0.5)))
    return sorted_values[rank - 1]


class _RssSampler:
    """Lấy mẫu RSS bằng psutil nếu có. Không có psutil thì trả về None."""

    def __init__(self) -> None:
        self.proc = psutil.Process() if psutil is not None else None
        self.peak = 0

    def sample(self) -> None:
        if self.proc is not None:
            self.peak = max(self.peak, self.proc.memory_info().rss)

    def peak_mb(self) -> float | None:
        return round(self.peak / 2**20, 1) if self.proc is not None else None


def _pct(part: int, total: int) -> float:
    return round(100 * part / total, 2) if total else 0.0


def analyze_repo(root: Path, name: str, *, keep_call_text: bool = False,
                 trace_memory: bool = True,
                 max_file_bytes: int = DEFAULT_MAX_FILE_BYTES) -> RepoAnalysis:
    listing = walk_repo(root)
    parser = new_parser()
    rss = _RssSampler()
    parse_times: list[float] = []
    files: list[FileResult] = []
    error_files: list[str] = []
    skipped_large: list[str] = []
    unreadable = 0
    non_utf8 = 0
    extract_total = 0.0
    read_total = 0.0

    if trace_memory:
        tracemalloc.start()
    rss.sample()
    wall_start = time.perf_counter()
    for path in listing.python_files:
        rel = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > max_file_bytes:
                skipped_large.append(rel)
                continue
            t_read = time.perf_counter()
            data = path.read_bytes()
            read_total += time.perf_counter() - t_read
        except OSError:
            unreadable += 1
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            non_utf8 += 1  # tree-sitter vẫn parse được byte; text được giải mã kiểu errors=replace
        t0 = time.perf_counter()
        tree = parser.parse(data)
        t1 = time.perf_counter()
        fr = extract(tree, rel, data, keep_call_text=keep_call_text)
        extract_total += time.perf_counter() - t1
        parse_times.append(t1 - t0)
        if fr.has_error:
            error_files.append(rel)
        files.append(fr)
        del tree
        rss.sample()

    t_resolve = time.perf_counter()
    index, resolutions = resolve_all(files)
    resolve_total = time.perf_counter() - t_resolve
    wall_total = time.perf_counter() - wall_start
    rss.sample()
    tracemalloc_peak: float | None = None
    if trace_memory:
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        tracemalloc_peak = round(peak / 2**20, 1)

    times = sorted(parse_times)
    parse_total = sum(times)
    n_files = len(files)

    kinds = Counter(r.kind for _, _, r in resolutions)
    via_by_kind: dict[str, Counter[str]] = {k: Counter() for k in KINDS}
    reasons: Counter[str] = Counter()
    unresolved_names: Counter[str] = Counter()
    external_roots: Counter[str] = Counter()
    ambiguous_sizes: list[int] = []
    for _, call, res in resolutions:
        via_by_kind[res.kind][res.via] += 1
        if res.kind == "unresolved_internal":
            reasons[res.reason] += 1
            if call.chain:
                unresolved_names[call.chain[-1]] += 1
        elif res.kind == "external":
            external_roots[res.external_root or res.via] += 1
        elif res.kind == "ambiguous":
            ambiguous_sizes.append(len(res.candidates))
    n_calls = len(resolutions)

    defs = [d for f in files for d in f.definitions]
    def_kinds = Counter(d.kind for d in defs)

    metrics: dict[str, Any] = {
        "repo": name,
        "scale": {
            "python_files": n_files,
            "python_lines": sum(f.lines for f in files),
            "non_python_files": listing.other_files,
            "top_non_python_extensions": dict(Counter(listing.other_extensions).most_common(10)),
            "skipped_large_files": len(skipped_large),
            "unreadable_files": unreadable,
            "non_utf8_files": non_utf8,
        },
        "performance": {
            "parse_total_s": round(parse_total, 3),
            "parse_p50_ms": round(percentile(times, 50) * 1000, 3),
            "parse_p95_ms": round(percentile(times, 95) * 1000, 3),
            "parse_max_ms": round(times[-1] * 1000, 3) if times else 0.0,
            "files_per_s": round(n_files / parse_total, 1) if parse_total else 0.0,
            "read_total_s": round(read_total, 3),
            "extract_total_s": round(extract_total, 3),
            "resolve_total_s": round(resolve_total, 3),
            "wall_total_s": round(wall_total, 3),
            "tracemalloc_peak_mb": tracemalloc_peak,
            "rss_peak_mb": rss.peak_mb(),
            "notes": [
                "parse_* chỉ đo parser.parse (phía C); extract/resolve là code Python của spike.",
                ("read_total_s là thời gian đọc file; lần đầu sau khi clone có thể rất lớn "
                "(cache đĩa nguội, antivirus quét file mới). Chạy lại để có số ổn định."),
                "tracemalloc chỉ đếm cấp phát của Python, KHÔNG đếm bộ nhớ phía C của tree-sitter.",
                "tracemalloc làm chậm phần Python; dùng --no-tracemalloc để đo thời gian sạch hơn.",
                "rss_peak_mb (nếu có psutil) là RSS lớn nhất lấy mẫu sau mỗi file, cả tiến trình.",
            ],
        },
        "errors": {
            "files_with_error": len(error_files),
            "error_rate_pct": _pct(len(error_files), n_files),
            "first_error_files": error_files[:MAX_ERROR_FILES],
            "skipped_large_files": skipped_large[:MAX_ERROR_FILES],
        },
        "extraction": {
            "classes": def_kinds.get("class", 0),
            "functions": def_kinds.get("function", 0),
            "methods": def_kinds.get("method", 0),
            "import_statements": sum(f.import_statements for f in files),
            "imported_names": sum(f.imported_names for f in files),
            "calls": n_calls,
            "module_variables": sum(f.module_variables for f in files),
            "parameters": sum(f.parameters for f in files),
            "local_variables": sum(f.local_variables for f in files),
            "unique_definition_ids": len(index.defs),
        },
        "call_edges": {
            "counts": {k: kinds.get(k, 0) for k in KINDS},
            "rates_pct": {k: _pct(kinds.get(k, 0), n_calls) for k in KINDS},
            "via": {k: dict(v.most_common()) for k, v in via_by_kind.items()},
            "unresolved_reasons": dict(reasons.most_common()),
            "ambiguous_avg_candidates": (round(sum(ambiguous_sizes) / len(ambiguous_sizes), 2)
                                         if ambiguous_sizes else 0.0),
            "top_unresolved_names": dict(unresolved_names.most_common(TOP_N)),
            "top_external_roots": dict(external_roots.most_common(TOP_N)),
        },
    }
    return RepoAnalysis(metrics, files, resolutions)
