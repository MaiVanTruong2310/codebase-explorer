"""Fixture cơ sở dữ liệu cho test integration và tenant_isolation.

Cần biến môi trường TEST_DATABASE_URL trỏ tới một DB riêng cho test (tên DB phải chứa
"test", vì fixture xóa toàn bộ bảng). Không có biến này thì các test cần DB bị bỏ qua.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from explorer.api.main import create_app
from explorer.core.config import get_settings
from explorer.store.db import make_engine, make_session_factory, normalize_url

BACKEND = Path(__file__).resolve().parents[1]


def _test_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("chưa đặt TEST_DATABASE_URL")
    database = make_url(normalize_url(url)).database or ""
    if "test" not in database:
        pytest.fail("TEST_DATABASE_URL phải trỏ tới DB có chữ 'test' trong tên")
    return url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = _test_url()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    eng = make_engine(url)
    yield eng
    eng.dispose()
    command.downgrade(cfg, "base")


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    with engine.begin() as conn:
        # Tài khoản không thuộc tenant nào (memberships), nên phải xoá riêng bảng users.
        # platform_settings không có khoá ngoại nên CASCADE không xoá; phải liệt kê (để chế độ
        # bảo trì của test trước không lọt sang test sau).
        conn.execute(text("TRUNCATE tenants, users, platform_settings CASCADE"))
    with make_session_factory(engine)() as s:
        yield s


@pytest.fixture()
def app_factory(engine: Engine, session: Session) -> Iterator[Callable[[], TestClient]]:
    """Mỗi lần gọi tạo một client riêng (một trình duyệt riêng, kho cookie riêng). Dùng cho
    test API có đăng nhập (test_auth_api.py, test_workspaces_api.py)."""
    app = create_app(make_session_factory(engine))
    clients: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app, follow_redirects=False)
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture()
def no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tắt chế độ chạy dưới tài khoản test khi không có cookie."""
    monkeypatch.setattr(get_settings(), "dev_auth_fallback", False)


RepoWriter = Callable[[Path, dict[str, str]], Path]


@pytest.fixture()
def write_repo() -> RepoWriter:
    """Hàm tạo repo mẫu: write_repo(thư_mục, {đường_dẫn: nội_dung}) -> thư_mục."""
    def write(root: Path, files: dict[str, str]) -> Path:
        for rel, src in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(src, encoding="utf-8")
        return root
    return write
