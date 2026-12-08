"""Khởi động nhanh môi trường phát triển: PostgreSQL (Docker), backend, frontend.

    python scripts/dev/start.py               # từ thư mục gốc dự án
    python scripts/dev/start.py --no-browser  # không tự mở trình duyệt

Windows: bấm đúp `start-dev.bat` ở thư mục gốc. Nhấn Ctrl+C để tắt backend và frontend
(container PostgreSQL vẫn chạy; tắt bằng `docker compose stop db`).

Cần đã cài môi trường một lần (`scripts/dev/setup.ps1`): `backend/.venv`, Node, Docker.
Chỉ dùng thư viện chuẩn, chạy được trên Windows và Linux. Không chạm tới git.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
IS_WINDOWS = os.name == "nt"

API_PORT = 8000
WEB_PORT = 5173
WEB_URL = f"http://localhost:{WEB_PORT}"
DOCKER_WAIT_S = 180  # Docker Desktop khởi động lần đầu có thể mất 1-2 phút
DB_WAIT_S = 60
SERVER_WAIT_S = 60


class StartError(Exception):
    """Lỗi kèm hướng dẫn cho người dùng; in ra rồi thoát, không in traceback."""


def log(msg: str) -> None:
    print(f"[start] {msg}", flush=True)


# ----- Docker -----

def _docker_desktop_dirs() -> list[Path]:
    """Các vị trí cài Docker Desktop chuẩn trên Windows (cài cho mọi người hoặc cho một user)."""
    dirs = []
    for env, sub in (("ProgramFiles", "Docker/Docker"),
                     ("LOCALAPPDATA", "Programs/DockerDesktop")):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / sub)
    return dirs


def find_docker() -> str:
    """Đường dẫn `docker`. Thử PATH trước, rồi thư mục cài Docker Desktop (khi PATH thiếu,
    ví dụ máy vừa cài lại). Thêm thư mục đó vào PATH để các lệnh con cũng thấy."""
    found = shutil.which("docker")
    if found:
        return found
    if IS_WINDOWS:
        for d in _docker_desktop_dirs():
            exe = d / "resources" / "bin" / "docker.exe"
            if exe.is_file():
                os.environ["PATH"] = f"{exe.parent}{os.pathsep}{os.environ.get('PATH', '')}"
                return str(exe)
    raise StartError("Không tìm thấy Docker. Cài Docker Desktop (Windows) hoặc Docker Engine.")


def docker_ready(docker: str) -> bool:
    return subprocess.run([docker, "info"], check=False, capture_output=True).returncode == 0


def ensure_docker_engine(docker: str) -> None:
    if docker_ready(docker):
        return
    if IS_WINDOWS:
        apps = [d / "Docker Desktop.exe" for d in _docker_desktop_dirs()]
        app = next((a for a in apps if a.is_file()), None)
        if app is None:
            raise StartError("Docker engine chưa chạy và không tìm thấy Docker Desktop để mở.")
        log("Docker engine chưa chạy, đang mở Docker Desktop...")
        subprocess.Popen([str(app)])
    else:
        raise StartError("Docker engine chưa chạy. Khởi động bằng: sudo systemctl start docker")
    deadline = time.monotonic() + DOCKER_WAIT_S
    while time.monotonic() < deadline:
        if docker_ready(docker):
            log("Docker engine đã sẵn sàng.")
            return
        time.sleep(3)
    raise StartError(f"Docker engine chưa sẵn sàng sau {DOCKER_WAIT_S} giây. Mở Docker Desktop "
                     "kiểm tra rồi chạy lại.")


def start_database(docker: str) -> None:
    log("Bật PostgreSQL (docker compose up -d db)...")
    run([docker, "compose", "up", "-d", "db"], cwd=ROOT)
    container = subprocess.run([docker, "compose", "ps", "-q", "db"], cwd=ROOT, check=False,
                               capture_output=True, text=True).stdout.strip()
    deadline = time.monotonic() + DB_WAIT_S
    while time.monotonic() < deadline:
        status = subprocess.run(
            [docker, "inspect", "--format", "{{.State.Health.Status}}", container],
            check=False, capture_output=True, text=True).stdout.strip()
        if status == "healthy":
            log("PostgreSQL sẵn sàng (localhost:5433).")
            return
        time.sleep(2)
    raise StartError(f"PostgreSQL chưa healthy sau {DB_WAIT_S} giây. Xem: docker compose logs db")


# ----- Backend, frontend -----

def venv_python() -> Path:
    exe = BACKEND / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    if not exe.is_file():
        raise StartError("Chưa có backend/.venv. Cài một lần bằng: "
                         "powershell -ExecutionPolicy Bypass -File scripts\\dev\\setup.ps1")
    return exe


def find_npm() -> str:
    npm = shutil.which("npm")  # Windows: npm.cmd
    if npm is None:
        raise StartError("Không tìm thấy npm. Cài Node.js 20 trở lên.")
    return npm


def run(cmd: list[str], cwd: Path) -> None:
    """Chạy một lệnh tới khi xong; lỗi thì dừng với thông báo rõ lệnh nào."""
    if subprocess.run(cmd, cwd=cwd, check=False).returncode != 0:
        raise StartError(f"Lệnh lỗi: {' '.join(cmd)}")


def port_in_use(port: int) -> bool:
    """Có server nghe ở `localhost:port` không. Thử mọi địa chỉ của localhost: Node trên
    Windows thường chỉ nghe ở IPv6 `::1` (Vite), còn uvicorn nghe ở IPv4 `127.0.0.1`."""
    for family, kind, proto, _, addr in socket.getaddrinfo("localhost", port,
                                                           type=socket.SOCK_STREAM):
        with socket.socket(family, kind, proto) as s:
            s.settimeout(0.5)
            if s.connect_ex(addr) == 0:
                return True
    return False


def wait_port(port: int, proc: subprocess.Popen[str]) -> bool:
    deadline = time.monotonic() + SERVER_WAIT_S
    while time.monotonic() < deadline:
        if port_in_use(port):
            return True
        if proc.poll() is not None:
            return False
        time.sleep(0.5)
    return False


def spawn(name: str, cmd: list[str], cwd: Path) -> subprocess.Popen[str]:
    """Chạy một server nền, in từng dòng log với tiền tố `[name]`. Tách nhóm tiến trình để
    tắt được cả cây (npm sinh tiến trình con)."""
    # Windows: nhóm tiến trình mới (Ctrl+C của console không tới con, ta tự tắt cả cây).
    # Linux: session mới để killpg tắt cả nhóm. Mỗi hệ bỏ qua tham số của hệ kia.
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        start_new_session=not IS_WINDOWS)

    def pump() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            print(f"[{name}] {line.rstrip()}", flush=True)

    threading.Thread(target=pump, daemon=True).start()
    return proc


def stop(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], check=False,
                       capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def source_stamp(root: Path) -> tuple[tuple[str, int], ...]:
    """Dấu của mã backend: (đường dẫn, mtime) mọi file .py. Đổi khi thêm, xoá hoặc sửa file.
    File biến mất giữa lúc liệt kê và lúc `stat` (file tạm của editor) thì bỏ qua, không làm
    sập vòng theo dõi."""
    stamps: list[tuple[str, int]] = []
    for p in root.rglob("*.py"):
        try:
            stamps.append((str(p), p.stat().st_mtime_ns))
        except FileNotFoundError:
            continue
    return tuple(sorted(stamps))


# Không dùng `uvicorn --reload`: trên Windows nó dừng worker bằng CTRL_C_EVENT, tín hiệu này
# tới mọi tiến trình chung console nên script này cũng bị Ctrl+C và tắt cả hệ thống; còn khi
# API ở nhóm tiến trình riêng thì Windows chặn Ctrl+C và worker cứ chạy code cũ. Script tự
# theo dõi file và khởi động lại API, chạy giống nhau trên Windows và Linux.
WATCH_EVERY_S = 1.0


# ----- Chạy -----

def main() -> int:
    ap = argparse.ArgumentParser(description="Khởi động PostgreSQL, backend và frontend.")
    ap.add_argument("--no-browser", action="store_true", help="không tự mở trình duyệt")
    args = ap.parse_args()

    python = venv_python()
    npm = find_npm()
    docker = find_docker()
    ensure_docker_engine(docker)
    start_database(docker)

    log("Cập nhật bảng (alembic upgrade head) và tài khoản test (seed)...")
    run([str(python), "-m", "alembic", "upgrade", "head"], cwd=BACKEND)
    run([str(python), "-m", "explorer.cli", "seed"], cwd=BACKEND)
    if not (FRONTEND / "node_modules").is_dir():
        log("Chưa có frontend/node_modules, đang chạy npm install...")
        run([npm, "install"], cwd=FRONTEND)

    procs: list[tuple[str, subprocess.Popen[str], int]] = []
    servers = [
        ("api", [str(python), "-m", "uvicorn", "explorer.api.main:app",
                 "--port", str(API_PORT)], BACKEND, API_PORT),
        ("web", [npm, "run", "dev"], FRONTEND, WEB_PORT),
    ]
    try:
        for name, cmd, cwd, port in servers:
            if port_in_use(port):
                log(f"Cổng {port} đã có tiến trình khác dùng, bỏ qua [{name}] (có thể đang chạy "
                    "sẵn). Kiểm tra bằng: netstat -ano | findstr :" + str(port))
                continue
            proc = spawn(name, cmd, cwd)
            procs.append((name, proc, port))
        if not procs:
            log(f"Backend và frontend đều đang chạy sẵn: {WEB_URL}")
            if not args.no_browser:
                webbrowser.open(WEB_URL)
            return 0
        for name, proc, port in procs:
            if not wait_port(port, proc):
                raise StartError(f"[{name}] không lên ở cổng {port}. Xem log phía trên.")

        log(f"Sẵn sàng: giao diện {WEB_URL} · API http://localhost:{API_PORT}/docs")
        log("Nhấn Ctrl+C để tắt backend và frontend.")
        if not args.no_browser:
            webbrowser.open(WEB_URL)
        commands = {name: (cmd, cwd) for name, cmd, cwd, _ in servers}
        stamp = source_stamp(BACKEND / "src")
        crashed: set[str] = set()
        while procs:
            time.sleep(WATCH_EVERY_S)
            current = source_stamp(BACKEND / "src")
            if current != stamp:
                stamp = current
                crashed.clear()
                for i, (name, proc, port) in enumerate(procs):
                    if name == "api":
                        log("Mã backend thay đổi, khởi động lại API...")
                        stop(proc)
                        cmd, cwd = commands[name]
                        procs[i] = (name, spawn(name, cmd, cwd), port)
                continue
            for name, proc, _ in procs:
                if proc.poll() is None:
                    continue
                if name != "api":
                    raise StartError(f"[{name}] đã dừng (mã {proc.returncode}). Xem log phía trên.")
                # API lỗi (thường do đang sửa dở): chờ lần sửa sau rồi chạy lại, không tắt cả hệ.
                if name not in crashed:
                    crashed.add(name)
                    log("API đã dừng. Sửa lỗi trong log phía trên; lưu file để chạy lại.")
    except KeyboardInterrupt:
        log("Đang tắt...")
    finally:
        for _, proc, _ in procs:
            stop(proc)
    log("Đã tắt backend và frontend. PostgreSQL vẫn chạy (tắt: docker compose stop db).")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # console Windows không phải UTF-8
    try:
        sys.exit(main())
    except StartError as exc:
        log(f"LỖI: {exc}")
        sys.exit(1)
