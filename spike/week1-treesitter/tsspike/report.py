"""Ghi kết quả: results/<repo>.json, results/summary.md, results/summary-public.md.

Kết quả chỉ chứa số liệu, đường dẫn tương đối và tên hàm, không chứa mã nguồn.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SUMMARY = "summary.md"
SUMMARY_PUBLIC = "summary-public.md"


def write_json(results_dir: Path, metrics: dict[str, Any]) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{metrics['repo']}.json"
    path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_all(results_dir: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and "repo" in data and "call_edges" in data:
            out.append(data)
    return out


def _fmt(value: Any) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:,.2f}" if value < 100 else f"{value:,.1f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---" if i == 0 else "---:" for i in range(len(headers))) + "|"]
    lines += ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def render_summary(all_metrics: list[dict[str, Any]], title: str, intro: str,
                   show_commit: bool = False) -> str:
    if not all_metrics:
        return f"# {title}\n\n{intro}\n\nChưa có kết quả nào.\n"
    scale_rows = []
    perf_rows = []
    extract_rows = []
    edge_rows = []
    for m in all_metrics:
        s, p, e, x, c = (m["scale"], m["performance"], m["errors"], m["extraction"],
                         m["call_edges"])
        repo = m["repo"] + (f" (`{m['commit'][:12]}`)" if show_commit and m.get("commit") else "")
        scale_rows.append([repo, s["python_files"], s["python_lines"], s["non_python_files"],
                           e["files_with_error"], e["error_rate_pct"]])
        perf_rows.append([m["repo"], p["parse_total_s"], p["parse_p50_ms"], p["parse_p95_ms"],
                          p["parse_max_ms"], p["files_per_s"], p.get("read_total_s"),
                          p["extract_total_s"],
                          p["resolve_total_s"], p["wall_total_s"], p["tracemalloc_peak_mb"],
                          p["rss_peak_mb"]])
        extract_rows.append([m["repo"], x["classes"], x["functions"], x["methods"],
                             x["import_statements"], x["calls"], x["module_variables"],
                             x["parameters"], x["local_variables"]])
        r = c["rates_pct"]
        edge_rows.append([m["repo"], x["calls"], r["resolved"], r["ambiguous"],
                          r["unresolved_internal"], r["external"],
                          c["ambiguous_avg_candidates"]])
    parts = [
        f"# {title}", "", intro, "",
        "## Quy mô và lỗi parse", "",
        _table(["Repo", "File .py", "Dòng", "File khác", "File lỗi", "% lỗi"], scale_rows), "",
        "## Hiệu năng", "",
        ("Thời gian parse chỉ tính `parser.parse`. tracemalloc không đếm bộ nhớ phía C của "
        "tree-sitter. RSS chỉ có khi cài psutil."), "",
        _table(["Repo", "Parse (s)", "p50 (ms)", "p95 (ms)", "max (ms)", "file/s",
                "Đọc (s)", "Extract (s)", "Resolve (s)", "Tổng (s)", "tracemalloc (MB)", "RSS (MB)"],
               perf_rows), "",
        "## Trích xuất", "",
        _table(["Repo", "Class", "Hàm", "Method", "Import", "Lời gọi", "Biến module",
                "Tham số", "Biến cục bộ"], extract_rows), "",
        "## Cạnh gọi hàm (heuristic theo tên)", "",
        _table(["Repo", "Lời gọi", "% resolved", "% ambiguous", "% unresolved_internal",
                "% external", "TB ứng viên/ambiguous"], edge_rows), "",
        ("Tỷ lệ resolved chưa phải độ chính xác. Độ chính xác lấy từ `measure.py score` "
        "sau khi gán nhãn thủ công."), "",
    ]
    return "\n".join(parts)


def write_summaries(results_dir: Path, public_names: set[str]) -> tuple[Path, Path]:
    all_metrics = load_all(results_dir)
    summary = results_dir / SUMMARY
    summary.write_text(render_summary(
        all_metrics, "Spike tuần 1: tổng hợp mọi repo đã chạy",
        "Dữ liệu cục bộ, có thể gồm repo riêng tư. **Không commit file này.**"),
        encoding="utf-8")
    public = [m for m in all_metrics if m.get("source") == "repos" and m["repo"] in public_names]
    summary_public = results_dir / SUMMARY_PUBLIC
    summary_public.write_text(render_summary(
        public, "Spike tuần 1: tổng hợp repo công khai",
        "Chỉ gồm các repo có trong `repos.manifest.json` (repo công khai, ghim theo commit). "
        "File này được phép chia sẻ.", show_commit=True), encoding="utf-8")
    return summary, summary_public
