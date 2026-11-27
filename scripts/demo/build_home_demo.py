"""Sinh dữ liệu demo Django cho hero của trang chủ từ API thật.

    python scripts/demo/build_home_demo.py --repo-id <uuid>
    python scripts/demo/build_home_demo.py --repo-id <uuid> --api http://localhost:8000/api

Cần backend đang chạy và repo Django đã được quét, ví dụ:

    python -m explorer.cli scan <thư_mục_django> --name django-demo

Script gọi `GET /repos/{id}`, `/impact` và `/graph` cho một số hàm Django quen thuộc,
rồi ghi kết quả vào `frontend/src/features/home/django-demo.json`. Trang chủ đọc file này
nên không gọi API khi mở. Chỉ lưu tên, đường dẫn, số dòng và số đếm; không lưu mã nguồn.
Chỉ dùng thư viện chuẩn.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "src" / "features" / "home" / "django-demo.json"

# Hàm được giới thiệu: (id node, tên hiển thị). Chọn để có đủ mức ảnh hưởng từ nhỏ tới lớn.
FOCUS: list[tuple[str, str]] = [
    ("django/urls/base.py::reverse", "reverse"),
    ("django/utils/timezone.py::now", "timezone.now"),
    ("django/utils/html.py::escape", "escape"),
    ("django/core/mail/__init__.py::send_mail", "send_mail"),
]

DEPTH = 5
MIN_CONFIDENCE = "medium"
MAX_LIMIT = 2000  # trần `limit` của API
MAX_CALLERS = 6
CALL_KINDS = {"CALLS", "MCP_CALLS", "DISPATCHES", "USES_FIXTURE"}
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}


def get_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=120) as resp:
        return json.load(resp)


def node_param(node_id: str) -> str:
    return urllib.parse.quote(node_id, safe="")


def build_focus(api: str, node_id: str, label: str) -> dict[str, Any]:
    """Số liệu một hàm: impact theo từng tầng và danh sách nơi gọi trực tiếp."""
    q = node_param(node_id)
    imp = get_json(f"{api}/impact?node={q}&depth={DEPTH}"
                   f"&min_confidence={MIN_CONFIDENCE}&limit={MAX_LIMIT}")
    if imp["truncated"]:
        raise SystemExit(f"{node_id}: impact vượt {MAX_LIMIT} phần tử, phân bố theo tầng sẽ thiếu")

    per_depth: dict[int, Counter[str]] = {d: Counter() for d in range(1, DEPTH + 1)}
    for item in imp["affected"]:
        per_depth[item["distance"]]["tests" if item["node"]["is_test"] else "code"] += 1
    counted_tests = sum(c["tests"] for c in per_depth.values())
    if counted_tests != imp["affected_tests_total"]:
        print(f"[cảnh báo] {node_id}: đếm được {counted_tests} test, "
              f"API báo {imp['affected_tests_total']}", file=sys.stderr)

    graph = get_json(f"{api}/graph?node={q}&depth=1&min_confidence={MIN_CONFIDENCE}")
    nodes = {n["id"]: n for n in graph["nodes"]}
    callers = [e for e in graph["edges"]
               if e["target"] == node_id and e["kind"] in CALL_KINDS]
    callers.sort(key=lambda e: (nodes[e["source"]]["is_test"], CONF_ORDER[e["confidence"]],
                                e["source"]))

    root = imp["root"]
    return {
        "id": node_id,
        "label": label,
        "path": root["path"],
        "line": root["line"],
        "affectedTotal": imp["affected_total"],
        "testsTotal": imp["affected_tests_total"],
        "byDepth": [{"depth": d, "code": c["code"], "tests": c["tests"]}
                    for d, c in per_depth.items()],
        "callersTotal": len(callers),
        "callers": [{"name": nodes[e["source"]]["qualname"],
                     "path": nodes[e["source"]]["path"],
                     "confidence": e["confidence"],
                     "isTest": nodes[e["source"]]["is_test"]}
                    for e in callers[:MAX_CALLERS]],
    }


def main() -> int:
    # Console Windows mặc định cp1252, không in được tiếng Việt.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo-id", required=True, help="id repo Django đã quét")
    ap.add_argument("--api", default="http://localhost:8000/api", help="gốc REST API")
    args = ap.parse_args()

    api = f"{args.api.rstrip('/')}/repos/{args.repo_id}"
    repo = get_json(api)
    if repo["status"] != "ready":
        raise SystemExit(f"repo chưa sẵn sàng: {repo['status']}")

    data = {
        "repo": "django",
        "commit": repo["commit_sha"],
        "pipelineVersion": repo["pipeline_version"],
        "generatedOn": date.today().isoformat(),
        "depth": DEPTH,
        "minConfidence": MIN_CONFIDENCE,
        "functions": [build_focus(api, node_id, label) for node_id, label in FOCUS],
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for f in data["functions"]:
        print(f"{f['label']:>14}: {f['affectedTotal']} hàm bị ảnh hưởng, "
              f"{f['testsTotal']} test, {f['callersTotal']} nơi gọi trực tiếp")
    print(f"đã ghi {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
