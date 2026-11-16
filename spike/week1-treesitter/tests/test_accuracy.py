"""sample và score (chấm độ chính xác) chạy được trên một repo tự tạo trong repos/<tên>/."""

import csv
from pathlib import Path

import pytest
from test_end_to_end import make_repo

import accuracy


def test_sample_score_on_temp_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repos, results = tmp_path / "repos", tmp_path / "results"
    make_repo(repos / "my-repo")
    common = ["--repos-dir", str(repos), "--results-dir", str(results)]

    assert accuracy.main([*common, "sample", "-n", "3", "--seed", "1"]) == 0
    labels = results / "my-repo-labels.csv"
    with labels.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3
    assert list(rows[0]) == accuracy.LABEL_COLUMNS
    rows[0]["label"], rows[1]["label"], rows[2]["label"] = "ok", "wrong", "skip"
    with labels.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=accuracy.LABEL_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    # sample lần nữa không được ghi đè nhãn đã gán
    assert accuracy.main([*common, "sample", "-n", "3"]) == 0
    assert "wrong" in labels.read_text(encoding="utf-8-sig")

    capsys.readouterr()
    assert accuracy.main([*common, "score"]) == 0
    out = capsys.readouterr().out
    assert "tổng" in out and "50.0%" in out
