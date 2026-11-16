"""Cấu hình đọc từ biến môi trường hoặc file `.env` ở thư mục gốc dự án."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(_PROJECT_ROOT / ".env", ".env"),
                                      env_file_encoding="utf-8", extra="ignore")

    database_url: str = ""
    # Tài khoản test dùng khi chưa có auth: mọi request chạy dưới tenant và người dùng này.
    dev_tenant_slug: str = "dev"
    dev_user_email: str = "test@codebase-explorer.local"
    # Cho phép API quét một thư mục trên máy chạy backend. Chỉ dùng khi phát triển cục bộ;
    # tắt khi triển khai (khi đó repo đến từ GitHub App).
    local_scan_enabled: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
