"""Kết nối PostgreSQL."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import get_settings

SUPABASE_TRANSACTION_POOLER_PORT = 6543


def normalize_url(url: str) -> str:
    """Dùng driver psycopg 3 cho URL dạng `postgresql://` hoặc `postgres://`."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if not url:
        raise RuntimeError("Chưa cấu hình DATABASE_URL (xem .env.example).")
    normalized = normalize_url(url)
    return create_engine(normalized, pool_pre_ping=True,
                         connect_args=connect_args_for(normalized))


def connect_args_for(url: str) -> dict[str, object]:
    """Tham số kết nối psycopg theo URL. Pooler chế độ transaction (Supabase Supavisor cổng
    6543) không giữ prepared statement giữa các giao dịch; psycopg tự tạo prepared statement
    sau vài lần chạy cùng câu lệnh nên phải tắt, nếu không sẽ lỗi "prepared statement already
    exists". Chế độ session (cổng 5432) và kết nối trực tiếp giữ mặc định."""
    if make_url(url).port == SUPABASE_TRANSACTION_POOLER_PORT:
        return {"prepare_threshold": None}
    return {}


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
