"""Đổi import path của Go thành thư mục trong repo (quyết định G2, `docs/design/go-plan.md`).

Mỗi `go.mod` khai báo một module: `module example.com/app` ở thư mục `svc/` nghĩa là import
`example.com/app/internal/db` là thư mục `svc/internal/db`. Repo có nhiều `go.mod` (hoặc
`go.work`) thì chọn module có đường dẫn khớp dài nhất. Không gọi lệnh `go`, không đọc
`replace` (đích của `replace` thường nằm ngoài repo), không đọc `vendor/`.

Import path không thuộc module nào của repo (thư viện chuẩn, thư viện ngoài) là external.
Repo không có `go.mod` (bố cục GOPATH cũ) thì mọi import là external.
"""

from __future__ import annotations

import re

_MODULE = re.compile(r'^\s*module\s+"?([^"\s]+)"?\s*(?://.*)?$')
GO_CONFIG_FILES = frozenset({"go.mod"})


def is_go_config(file_name: str) -> bool:
    return file_name in GO_CONFIG_FILES


def module_path(data: bytes) -> str | None:
    """Đường dẫn module trong nội dung `go.mod`, None nếu không có dòng `module`."""
    for raw in data.decode("utf-8", "replace").splitlines():
        m = _MODULE.match(raw)
        if m:
            return m.group(1)
    return None


class GoModules:
    def __init__(self, go_mods: dict[str, bytes]) -> None:
        """`go_mods`: đường dẫn tương đối của file `go.mod` -> nội dung."""
        mods: list[tuple[str, str]] = []
        for rel_path, data in go_mods.items():
            path = module_path(data)
            if path:
                mods.append((path, rel_path.rpartition("/")[0]))
        # Khớp dài nhất trước; cùng module ở hai thư mục (bản sao) thì lấy thư mục nông hơn.
        self.modules = sorted(mods, key=lambda m: (-len(m[0]), m[1].count("/"), m[1]))

    def module_dir(self, rel_dir: str) -> str | None:
        """Thư mục module chứa `rel_dir` (gần nhất), None nếu không có `go.mod` nào bao nó."""
        best: str | None = None
        for _, d in self.modules:
            if (d == "" or rel_dir == d or rel_dir.startswith(d + "/")) and (
                    best is None or len(d) > len(best)):
                best = d
        return best

    def dir_for(self, import_path: str) -> str | None:
        """Thư mục tương đối (gốc repo là "") của một import path thuộc module trong repo,
        hoặc None nếu import path nằm ngoài mọi module của repo."""
        for path, d in self.modules:
            if import_path == path or import_path.startswith(path + "/"):
                rest = import_path[len(path):].lstrip("/")
                if d and rest:
                    return f"{d}/{rest}"
                return d or rest
        return None
