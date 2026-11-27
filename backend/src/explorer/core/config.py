"""Cấu hình đọc từ biến môi trường hoặc file `.env` ở thư mục gốc dự án."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(_PROJECT_ROOT / ".env", ".env"),
                                      env_file_encoding="utf-8", extra="ignore")

    database_url: str = ""
    # Tài khoản test (tạo bằng `python -m explorer.cli seed`).
    dev_tenant_slug: str = "dev"
    dev_user_email: str = "test@codebase-explorer.local"
    # Request không có cookie phiên thì chạy dưới tài khoản test, để giao diện chưa có màn
    # đăng nhập vẫn dùng được khi phát triển cục bộ. PHẢI tắt khi triển khai: bật thì ai cũng
    # vào được với quyền admin của tenant test.
    dev_auth_fallback: bool = True
    # Cho phép API quét một thư mục trên máy chạy backend. Chỉ dùng khi phát triển cục bộ;
    # tắt khi triển khai (khi đó repo đến từ GitHub App).
    local_scan_enabled: bool = True

    # Auth (docs/design/auth-and-access.md).
    # Địa chỉ giao diện: dùng để tạo link mời và chuyển hướng sau khi đăng nhập GitHub.
    app_base_url: str = "http://localhost:5173"
    # Request thay đổi dữ liệu có header Origin ngoài danh sách này bị từ chối (chống CSRF).
    allowed_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173",
                                  "http://localhost:8000", "http://127.0.0.1:8000"]
    # Cookie chỉ gửi qua HTTPS. Bật khi triển khai.
    cookie_secure: bool = False
    session_ttl_days: int = 30
    # Phiên khi người dùng bỏ chọn "ghi nhớ đăng nhập": cookie mất khi đóng trình duyệt.
    session_short_ttl_hours: int = 12
    invite_ttl_days: int = 7
    # Số lần đăng nhập sai cho phép trong cửa sổ thời gian, đếm theo email và theo IP.
    login_max_failures: int = 10
    login_window_minutes: int = 15

    # Đăng nhập GitHub qua GitHub App (user authorization). Để trống thì tắt.
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    # Để trống thì dùng {app_base_url}/api/auth/github/callback.
    github_oauth_redirect_url: str = ""

    # Đăng nhập Google (OAuth client loại "Web application" trên Google Cloud). Để trống thì
    # tắt. Redirect URI phải khai báo trên Google Cloud trùng với google_redirect_url.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    # Để trống thì dùng {app_base_url}/api/auth/google/callback.
    google_oauth_redirect_url: str = ""

    @property
    def github_enabled(self) -> bool:
        return bool(self.github_client_id and self.github_client_secret.get_secret_value())

    @property
    def github_redirect_url(self) -> str:
        return (self.github_oauth_redirect_url
                or f"{self.app_base_url.rstrip('/')}/api/auth/github/callback")

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())

    @property
    def google_redirect_url(self) -> str:
        return (self.google_oauth_redirect_url
                or f"{self.app_base_url.rstrip('/')}/api/auth/google/callback")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
