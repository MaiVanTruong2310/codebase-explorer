"""Lệnh dòng lệnh cho core, chạy dưới tài khoản test (chưa có auth).

    python -m explorer.cli seed                  # tạo tenant và tài khoản test
    python -m explorer.cli scan THƯ_MỤC [--name TÊN]
    python -m explorer.cli repos                 # liệt kê repo đã quét
    python -m explorer.cli ops-key               # tạo khoá Operator (chế độ bảo trì)
    python -m explorer.cli mfa-key               # tạo khoá mã hoá secret xác thực 2 lớp

Cần DATABASE_URL và đã chạy `alembic upgrade head`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from .auth.mfa import new_encryption_key
from .ops.keys import hash_key, new_key
from .store.db import make_engine, make_session_factory
from .store.seed import ensure_dev_account
from .tenancy import create_repo, dev_context, find_repo_by_name, list_repos, open_repo
from .worker.scan_orchestrator import scan_repo


def cmd_seed(session: Session, _args: argparse.Namespace) -> int:
    user = ensure_dev_account(session)
    session.commit()
    print(f"tài khoản test: {user.email} (owner của workspace test, chưa có mật khẩu)")
    return 0


def cmd_scan(session: Session, args: argparse.Namespace) -> int:
    path = Path(args.path).expanduser().resolve()
    if not path.is_dir():
        print(f"lỗi: không phải thư mục: {args.path}", file=sys.stderr)
        return 1
    ctx = dev_context(session)
    name = args.name or path.name
    repo = find_repo_by_name(session, ctx, name)
    if repo is None:
        repo = create_repo(session, ctx, name, str(path))
    else:
        repo.source_path = str(path)
    graph = scan_repo(session, open_repo(session, ctx, repo.id))
    s = graph.stats
    print(f"{name}: {s['python_files']} file .py, node {s['nodes']}, cạnh {s['edges']}, "
          f"ref {s['refs']}")
    print(f"repo id: {repo.id}")
    return 0


def cmd_repos(session: Session, _args: argparse.Namespace) -> int:
    for repo in list_repos(session, dev_context(session)):
        when = repo.scanned_at.isoformat(timespec="seconds") if repo.scanned_at else "-"
        print(f"{repo.id}  {repo.status:<8}  {when}  {repo.name}")
    return 0


def cmd_ops_key() -> int:
    """In khoá Operator mới đúng một lần, kèm giá trị đặt cho OPS_KEY_SHA256 trên máy chủ.
    Khoá không được lưu ở đâu; mất khoá thì tạo khoá mới và đổi biến môi trường."""
    raw = new_key()
    print("Khoá Operator (chỉ hiện lần này, cất vào trình quản lý mật khẩu):")
    print(f"  {raw}")
    print("Đặt biến môi trường trên máy chủ backend:")
    print(f"  OPS_KEY_SHA256={hash_key(raw)}")
    return 0


def cmd_mfa_key() -> int:
    """In khoá mã hoá secret TOTP mới (auth/mfa.py) để đặt vào MFA_ENCRYPTION_KEY. Khoá không
    được lưu ở đâu khác; mất khoá thì người đã bật MFA phải dùng mã khôi phục."""
    print("Đặt biến môi trường trên máy chủ backend (cất bản sao vào trình quản lý mật khẩu):")
    print(f"  MFA_ENCRYPTION_KEY={new_encryption_key()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m explorer.cli")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("seed", help="tạo tenant và tài khoản test").set_defaults(func=cmd_seed)
    p_scan = sub.add_parser("scan", help="quét một thư mục và ghi đồ thị")
    p_scan.add_argument("path")
    p_scan.add_argument("--name", help="tên repo (mặc định: tên thư mục)")
    p_scan.set_defaults(func=cmd_scan)
    sub.add_parser("repos", help="liệt kê repo").set_defaults(func=cmd_repos)
    sub.add_parser("ops-key", help="tạo khoá Operator mới (không cần DB)")
    sub.add_parser("mfa-key", help="tạo khoá mã hoá secret MFA (không cần DB)")
    args = ap.parse_args(argv)
    if args.command == "ops-key":
        return cmd_ops_key()
    if args.command == "mfa-key":
        return cmd_mfa_key()

    factory = make_session_factory(make_engine())
    with factory() as session:
        return int(args.func(session, args))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    sys.exit(main())
