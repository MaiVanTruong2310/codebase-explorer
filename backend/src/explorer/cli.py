"""Lệnh dòng lệnh cho core, chạy dưới tài khoản test (chưa có auth).

    python -m explorer.cli seed                  # tạo tenant và tài khoản test
    python -m explorer.cli scan THƯ_MỤC [--name TÊN]
    python -m explorer.cli repos                 # liệt kê repo đã quét
    python -m explorer.cli contracts-sweep       # thư nhắc hợp đồng Enterprise sắp hết hạn
    python -m explorer.cli expire-plans          # hạ về Starter workspace quá hạn gia hạn
    python -m explorer.cli ops-key               # tạo khoá Operator (chế độ bảo trì)
    python -m explorer.cli mfa-key               # tạo khoá mã hoá secret xác thực 2 lớp
    python -m explorer.cli ops-account TÊN       # tài khoản Operator trên web (mật khẩu + TOTP)

Cần DATABASE_URL và đã chạy `alembic upgrade head`.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from .auth.mfa import new_encryption_key
from .billing.period import expire_all
from .ops.keys import hash_key, new_key
from .ops.operator_auth import new_account
from .store.db import make_engine, make_session_factory
from .store.seed import ensure_dev_account
from .tenancy import create_repo, dev_context, find_repo_by_name, list_repos, open_repo
from .worker.scan_orchestrator import scan_repo


def cmd_expire_plans(session: Session, _args: argparse.Namespace) -> int:
    """Đưa mọi workspace quá hạn chót gia hạn về Starter (billing/period.py). Chạy định kỳ."""
    ids = expire_all(session)
    session.commit()
    print(f"đã hạ về Starter {len(ids)} workspace quá hạn")
    return 0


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


def cmd_contracts_sweep(session: Session, _args: argparse.Namespace) -> int:
    """Gửi thư nhắc hợp đồng sắp hết hạn tới owner các công ty Enterprise (chạy định kỳ)."""
    from .auth.sessions import now
    from .billing.contract_reminders import sweep
    from .core.config import get_settings
    from .mail import make_mailer

    result = sweep(session, make_mailer(get_settings()), now())
    print(f"đã gửi {result.sent} thư cho {result.companies} công ty; "
          f"{result.skipped_no_owner} công ty không còn owner")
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


def _read_password() -> str:
    """Mật khẩu nhập ẩn, hoặc đọc từ stdin khi được pipe vào (console Windows thường không
    cho dán vào ô nhập ẩn): `Get-Clipboard -Raw | python -m explorer.cli ops-account TÊN`."""
    if sys.stdin.isatty():
        password = getpass.getpass("Mật khẩu Operator (nhập ẩn): ")
        if password != getpass.getpass("Nhập lại: "):
            raise SystemExit("Hai lần nhập không khớp.")
        return password
    password = sys.stdin.buffer.read().decode("utf-8-sig").rstrip("\r\n")
    if "\n" in password or "\r" in password:
        raise SystemExit("Mật khẩu đọc từ stdin có nhiều dòng; chỉ đưa vào đúng mật khẩu.")
    return password


def cmd_ops_account(login: str, qr_file: str | None) -> int:
    """In ba biến môi trường cho tài khoản Operator trên web và mã QR để thêm vào ứng dụng
    Authenticator. Mật khẩu không được in hay lưu; chỉ in bản băm argon2id."""
    try:
        acc = new_account(login, _read_password())
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    import segno

    qr = segno.make(acc.otpauth_uri, error="m")
    print("Quét mã QR này bằng Microsoft Authenticator / Google Authenticator:")
    qr.terminal(compact=True)
    if qr_file:
        qr.save(qr_file, scale=6, border=2)
        print(f"Đã lưu mã QR vào {qr_file} (xoá file sau khi quét).")
    print(f"Không quét được thì nhập khoá thủ công (loại TOTP): {acc.totp_secret}")
    print()
    print("Đặt các biến bí mật sau trên máy chủ backend (Railway), rồi deploy lại:")
    print(f"  OPS_LOGIN={acc.login}")
    print(f"  OPS_PASSWORD_HASH={acc.password_hash}")
    print(f"  OPS_TOTP_SECRET={acc.totp_secret}")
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
    sub.add_parser("contracts-sweep",
                   help="gửi thư nhắc hợp đồng Enterprise sắp hết hạn (chạy định kỳ)"
                   ).set_defaults(func=cmd_contracts_sweep)
    sub.add_parser("expire-plans", help="hạ về Starter các workspace quá hạn gia hạn"
                   ).set_defaults(func=cmd_expire_plans)
    sub.add_parser("ops-key", help="tạo khoá Operator mới (không cần DB)")
    sub.add_parser("mfa-key", help="tạo khoá mã hoá secret MFA (không cần DB)")
    p_ops = sub.add_parser("ops-account",
                           help="tạo tài khoản Operator trên web: mật khẩu + TOTP (không cần DB)")
    p_ops.add_argument("login")
    p_ops.add_argument("--qr-file", help="lưu thêm mã QR ra file (.png hoặc .svg)")
    args = ap.parse_args(argv)
    if args.command == "ops-key":
        return cmd_ops_key()
    if args.command == "ops-account":
        return cmd_ops_account(args.login, args.qr_file)
    if args.command == "mfa-key":
        return cmd_mfa_key()

    factory = make_session_factory(make_engine())
    with factory() as session:
        return int(args.func(session, args))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    sys.exit(main())
