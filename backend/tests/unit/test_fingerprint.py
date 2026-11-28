"""Hash thân node (analysis/fingerprint.py)."""

from __future__ import annotations

from pathlib import Path

from explorer.analysis import analyze
from explorer.analysis.fingerprint import body_hash

SRC = "class A:\n    def f(self):\n        return 1\n\n\ndef g():\n    return 2\n"


def test_hash_ignores_indent_and_blank_lines() -> None:
    a = ["def f():", "    x = 1", "", "    return x"]
    b = ["def f():", "        x = 1", "    return x   "]
    assert body_hash(a, 1, 4) == body_hash(b, 1, 3)
    c = ["def f():", "    x = 2", "    return x"]
    assert body_hash(a, 1, 4) != body_hash(c, 1, 3)
    assert len(body_hash(a, 1, 4)) == 16


def _hashes(root: Path) -> dict[str, str | None]:
    return {n.id: n.body_hash for n in analyze(root).nodes}


def test_analyze_sets_hashes(tmp_path: Path) -> None:
    (tmp_path / "m.py").write_text(SRC, encoding="utf-8")
    before = _hashes(tmp_path)
    assert before["m.py::A.f"] and before["m.py::g"] and before["m.py"]
    assert before["."] is None  # thư mục không có hash

    # Sửa thân g: g, file đổi hash; A và A.f giữ nguyên.
    (tmp_path / "m.py").write_text(SRC.replace("return 2", "return 3"), encoding="utf-8")
    after = _hashes(tmp_path)
    assert after["m.py::g"] != before["m.py::g"]
    assert after["m.py"] != before["m.py"]
    assert after["m.py::A"] == before["m.py::A"]
    assert after["m.py::A.f"] == before["m.py::A.f"]

    # Chỉ thêm dòng trống phía trên: số dòng đổi nhưng hash không đổi.
    (tmp_path / "m.py").write_text("\n\n" + SRC.replace("return 2", "return 3"),
                                   encoding="utf-8")
    shifted = _hashes(tmp_path)
    assert shifted["m.py::g"] == after["m.py::g"] and shifted["m.py::A"] == after["m.py::A"]
