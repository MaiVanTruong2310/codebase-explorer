"""Chuẩn một thư mục: một repo tự tạo trong repos/<tên>/ chạy được qua fetch và run."""

import json
from pathlib import Path

import measure


def make_repo(root: Path) -> None:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("from .a import f\n", encoding="utf-8")
    (root / "pkg" / "a.py").write_text(
        "import json\n\ndef f(x):\n    return g(x)\n\ndef g(x):\n    return json.dumps(x)\n",
        encoding="utf-8")
    (root / "main.py").write_text("from pkg import f\nf(1)\nprint('xin chào')\n",
                                  encoding="utf-8")
    (root / "broken.py").write_bytes(b"def oops(:\n  pass\n\xff\xfe\n")  # lỗi cú pháp, không UTF-8
    (root / "README.md").write_text("doc", encoding="utf-8")
    (root / ".venv" / "lib").mkdir(parents=True)
    (root / ".venv" / "lib" / "skip.py").write_text("x = 1\n", encoding="utf-8")


def test_run_on_temp_repo(tmp_path: Path) -> None:
    repos, results = tmp_path / "repos", tmp_path / "results"
    make_repo(repos / "my-repo")
    manifest = tmp_path / "repos.manifest.json"
    manifest.write_text(json.dumps({"repos": [
        {"name": "my-repo", "url": "https://example.invalid/my-repo.git"}]}), encoding="utf-8")
    common = ["--repos-dir", str(repos), "--results-dir", str(results),
              "--manifest", str(manifest), "--local-manifest", str(tmp_path / "none.json")]

    assert measure.main([*common, "run", "--no-tracemalloc"]) == 0
    data = json.loads((results / "my-repo.json").read_text(encoding="utf-8"))
    assert data["scale"]["python_files"] == 4  # .venv bị bỏ qua
    assert data["scale"]["non_python_files"] == 1
    assert data["scale"]["non_utf8_files"] == 1
    assert data["errors"]["first_error_files"] == ["broken.py"]
    assert data["extraction"]["functions"] == 3
    assert data["call_edges"]["counts"]["resolved"] >= 2
    assert data["source"] == "repos"
    assert "my-repo" in (results / "summary-public.md").read_text(encoding="utf-8")
    # Kết quả không chứa đường dẫn tuyệt đối của máy
    assert str(tmp_path) not in (results / "my-repo.json").read_text(encoding="utf-8")


def test_repo_path_is_not_public(tmp_path: Path) -> None:
    other = tmp_path / "anywhere" / "my-repo"
    make_repo(other)
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"repos": [
        {"name": "my-repo", "url": "https://example.invalid/x.git"}]}), encoding="utf-8")
    results = tmp_path / "results"
    assert measure.main(["--results-dir", str(results), "--manifest", str(manifest),
                         "run", "--no-tracemalloc", "--repo-path", str(other)]) == 0
    assert "my-repo" not in (results / "summary-public.md").read_text(encoding="utf-8")
    assert "my-repo" in (results / "summary.md").read_text(encoding="utf-8")


def test_fetch_copies_local_path_and_skips_optional(tmp_path: Path) -> None:
    src = tmp_path / "src-repo"
    make_repo(src)
    (src / ".git").mkdir()
    local = tmp_path / "repos.local.json"
    local.write_text(json.dumps({"repos": [
        {"name": "copied", "path": str(src)},
        {"name": "gone", "path": str(tmp_path / "missing"), "optional": True}]}),
        encoding="utf-8")
    repos = tmp_path / "repos"
    assert measure.main(["--repos-dir", str(repos), "--manifest", str(tmp_path / "none.json"),
                         "--local-manifest", str(local), "fetch"]) == 0
    assert (repos / "copied" / "pkg" / "a.py").is_file()
    assert not (repos / "copied" / ".git").exists()
    assert not (repos / "copied" / ".venv").exists()
    assert not (repos / "gone").exists()
