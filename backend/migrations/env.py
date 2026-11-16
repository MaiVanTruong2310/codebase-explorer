"""Môi trường Alembic. URL lấy từ `sqlalchemy.url` nếu caller đặt (test), nếu không thì
từ DATABASE_URL."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from explorer.core.config import get_settings
from explorer.store.db import make_engine, normalize_url
from explorer.store.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _url() -> str | None:
    return config.get_main_option("sqlalchemy.url") or None


def run_migrations_offline() -> None:
    """In SQL (`alembic upgrade head --sql`), không cần kết nối."""
    url = _url() or get_settings().database_url
    context.configure(url=normalize_url(url) if url else None,
                      dialect_name=None if url else "postgresql",
                      target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(_url())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
