"""Cấu hình đọc từ biến môi trường hoặc file `.env` ở thư mục gốc dự án."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(_PROJECT_ROOT / ".env", ".env"),
                                      env_file_encoding="utf-8", extra="ignore")

    database_url: str = ""
    # Xác minh domain công ty bằng bản ghi TXT: hỏi DNS qua DNS-over-HTTPS (JSON). Chỉ gửi tên
    # domain (thông tin công khai) tới dịch vụ này; đổi sang dịch vụ khác nếu cần.
    dns_doh_url: str = "https://cloudflare-dns.com/dns-query"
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
    # Cho phép thêm repo GitHub công khai theo URL (tải tarball vào thư mục tạm rồi quét).
    # Tạm thời cho tới khi có GitHub App; chỉ đọc repo công khai, không dùng token.
    github_scan_enabled: bool = True
    # Giới hạn dung lượng tarball tải về (byte, đã nén). Vượt thì dừng và báo lỗi.
    github_max_tarball_bytes: int = 200_000_000
    # Chặn truy cập tạm thời bằng HTTP Basic cho mọi route /api (trừ /api/health) khi
    # triển khai công khai mà chưa có auth. Để trống mật khẩu thì tắt. Không ghi giá trị
    # này vào code hay log; đặt qua biến môi trường (Secrets Manager khi chạy trên AWS).
    basic_auth_user: str = "explorer"
    basic_auth_password: str = ""
    # Header chứa IP client do proxy phía trước GHI ĐÈ (không nối thêm), ví dụ `x-real-ip` của
    # edge Railway. Để trống: dùng địa chỉ kết nối TCP. Không bao giờ đọc `X-Forwarded-For`
    # vì client tự thêm được giá trị vào đó (api/client_ip.py).
    client_ip_header: str = ""
    # Proxy phía trước dùng HTTPS: tin `X-Forwarded-Proto` để URL chuyển hướng là https.
    trust_forwarded_proto: bool = False

    # Auth (docs/design/auth-and-access.md).
    # Địa chỉ giao diện: dùng để tạo link mời và chuyển hướng sau khi đăng nhập GitHub.
    app_base_url: str = "http://localhost:5173"
    # Request thay đổi dữ liệu có header Origin ngoài danh sách này bị từ chối (chống CSRF).
    allowed_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173",
                                  "http://localhost:8000", "http://127.0.0.1:8000"]
    # Cookie chỉ gửi qua HTTPS. Bật khi triển khai.
    cookie_secure: bool = False
    # Gửi email (mail/sender.py). "log": không gửi, chỉ ghi log (máy dev, test); "resend":
    # gọi API HTTP của Resend (Railway chặn SMTP ở gói thấp nên không dùng SMTP).
    email_backend: str = "log"
    # Khoá API Resend; chỉ đặt qua biến môi trường RESEND_API_KEY, không ghi vào code hay log.
    resend_api_key: SecretStr = SecretStr("")
    # Địa chỉ gửi. Phải thuộc tên miền đã xác minh trên Resend; onboarding@resend.dev chỉ gửi
    # được tới email chủ tài khoản Resend (dùng để thử).
    email_from: str = "Codebase Explorer <onboarding@resend.dev>"
    email_verify_ttl_hours: int = 24
    password_reset_ttl_minutes: int = 60
    # Số email tối đa mỗi giờ cho mỗi người nhận / mỗi IP (chống spam hộp thư người khác).
    email_max_per_target_hour: int = 5
    email_max_per_ip_hour: int = 30

    # Trang tài liệu API (/docs, /openapi.json). Để trống: chỉ bật khi app_base_url là máy
    # cục bộ, nên bản triển khai tự tắt (không lộ danh sách endpoint). Đặt true/false để ép.
    api_docs_enabled: bool | None = None
    # Thời hạn tối đa của phiên "ghi nhớ đăng nhập", tính từ lúc đăng nhập (không gia hạn).
    # Quá hạn phải đăng nhập lại và nhập mã xác thực 2 lớp nếu tài khoản đã bật.
    session_ttl_days: int = 3
    # Phiên khi người dùng bỏ chọn "ghi nhớ đăng nhập": cookie mất khi đóng trình duyệt.
    session_short_ttl_hours: int = 12
    invite_ttl_days: int = 7
    # Số ngày giữ IP đăng nhập (bảng login_ips, sessions.login_ip/last_ip) kể từ lần cuối
    # thấy IP đó; quá hạn thì xoá (auth/login_ips.py). IP là dữ liệu cá nhân, không giữ mãi.
    login_ip_retention_days: int = 90
    # Số lần đăng nhập sai cho phép trong cửa sổ thời gian, đếm theo email và theo IP.
    login_max_failures: int = 10
    login_window_minutes: int = 15

    # Khoá mã hoá secret TOTP của xác thực 2 lớp (auth/mfa.py): 32 byte ngẫu nhiên dạng
    # base64, chỉ đặt qua biến môi trường MFA_ENCRYPTION_KEY. Tạo bằng
    # `python -m explorer.cli mfa-key`. Để trống: máy dev (dev_auth_fallback bật) dùng khoá
    # dev cố định; bản triển khai tắt MFA (bật MFA trả 503). Mất khoá thì mọi tài khoản đã bật
    # MFA phải đăng nhập bằng mã khôi phục.
    mfa_encryption_key: SecretStr = SecretStr("")
    # Phiên bản khoá ghi kèm mỗi secret, tăng khi xoay khoá (docs/security/).
    mfa_key_version: int = 1

    # Khoá Operator (chủ nền tảng) cho API /api/ops (chế độ bảo trì): chỉ lưu SHA-256 dạng hex
    # của khoá, không lưu khoá gốc. Tạo bằng `python -m explorer.cli ops-key`. Để trống thì
    # API Operator tắt (404).
    ops_key_sha256: str = ""
    # Tài khoản đăng nhập khu Operator trên web (ops/operator_auth.py): tên đăng nhập, bản băm
    # argon2id của mật khẩu và secret TOTP (Base32) cho xác thực 2 lớp. Tạo cả ba bằng
    # `python -m explorer.cli ops-account <tên>`. Thiếu một trong ba thì không đăng nhập được
    # trên web (MFA là bắt buộc với Operator). Chỉ đặt qua biến môi trường bí mật.
    ops_login: str = ""
    ops_password_hash: SecretStr = SecretStr("")
    ops_totp_secret: SecretStr = SecretStr("")

    # Tài khoản nhận tiền khi nâng gói bằng chuyển khoản VietQR (billing/vietqr.py). Đây là
    # thông tin công khai in trên mã QR, không phải bí mật. Thiếu BIN hoặc số tài khoản thì
    # không tạo được yêu cầu nâng gói (503).
    billing_bank_bin: str = ""  # BIN 6 số của ngân hàng (danh sách NAPAS)
    billing_account_no: str = ""
    billing_account_name: str = ""  # chữ in hoa không dấu, chỉ để hiển thị
    billing_bank_name: str = ""  # tên ngân hàng, chỉ để hiển thị

    # Khoá ký cookie state của đăng nhập GitHub/Google (auth/github.py::OAuthState). Để trống:
    # mỗi tiến trình tự sinh khoá ngẫu nhiên (đủ khi chỉ chạy một tiến trình). Chạy nhiều tiến
    # trình hoặc nhiều máy thì phải đặt cùng một giá trị ngẫu nhiên dài.
    oauth_state_key: SecretStr = SecretStr("")

    # Đăng nhập GitHub qua GitHub App (user authorization). Để trống thì tắt.
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    # Để trống thì dùng {app_base_url}/api/auth/github/callback.
    github_oauth_redirect_url: str = ""
    # Cài GitHub App để đọc repo (kể cả private) của người dùng
    # (docs/design/github-private-repos-plan.md). Thiếu một trong ba giá trị đầu thì tắt.
    # `github_app_slug`: phần cuối của https://github.com/apps/<slug>.
    github_app_id: str = ""
    github_app_slug: str = ""
    # Khoá riêng PEM của App. Đặt qua biến môi trường; chấp nhận `\n` viết dạng chữ.
    github_app_private_key: SecretStr = SecretStr("")
    # Secret kiểm chữ ký webhook. Để trống thì endpoint webhook trả 404.
    github_webhook_secret: SecretStr = SecretStr("")

    # Đăng nhập Google (OAuth client loại "Web application" trên Google Cloud). Để trống thì
    # tắt. Redirect URI phải khai báo trên Google Cloud trùng với google_redirect_url.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    # Để trống thì dùng {app_base_url}/api/auth/google/callback.
    google_oauth_redirect_url: str = ""

    # Trợ lý tư vấn trên trang công khai (assistant/). Khoá DeepSeek chỉ đặt qua biến môi trường
    # DEEPSEEK_API_KEY, không ghi vào code hay log. Để trống thì trợ lý chỉ trả lời từ bộ câu hỏi
    # thường gặp, không gọi AI. Tới DeepSeek chỉ gửi câu khách gõ trong khung chat và bảng giá
    # công khai; không gửi dữ liệu tài khoản, repo hay mã nguồn. Tắt hẳn bằng ASSISTANT_ENABLED.
    assistant_enabled: bool = True
    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_base_url: str = "https://api.deepseek.com"
    assistant_model: str = "deepseek-flash"
    assistant_max_output_tokens: int = 500
    assistant_timeout_seconds: float = 20.0
    # Trần số lượt hỏi mỗi giờ, đếm trong bộ nhớ một tiến trình: mỗi IP, và toàn hệ thống (để
    # chi phí không vượt tầm kiểm soát khi bị lạm dụng).
    assistant_max_per_ip_hour: int = 30
    assistant_max_total_per_hour: int = 600
    # Số lượt gọi AI cùng lúc tối đa (mỗi lượt giữ một luồng tới assistant_timeout_seconds);
    # vượt thì trả lời bằng FAQ ngay.
    assistant_max_concurrent: int = 4

    # MCP connector cho Claude (docs/design/mcp-server.md). Endpoint `/api/mcp` và OAuth ở
    # `/api/oauth/*`, `/.well-known/*`; địa chỉ công khai lấy theo `app_base_url` (giao diện
    # chuyển tiếp `/api` và `/.well-known` tới backend). Tắt thì các route này trả 404.
    mcp_enabled: bool = True
    mcp_access_token_minutes: int = 60
    mcp_refresh_token_days: int = 30
    mcp_code_minutes: int = 5
    # Trần số client đăng ký qua DCR mỗi giờ (mỗi IP): Claude đăng ký client mới ở mỗi lần
    # kết nối nên con số này cần rộng, nhưng phải có trần để không bị làm đầy bảng.
    mcp_register_max_per_ip_hour: int = 30

    @property
    def mcp_resource_url(self) -> str:
        """URL của MCP server như người dùng nhập vào Claude; cũng là `resource` trong metadata."""
        return f"{self.app_base_url.rstrip('/')}/api/mcp"

    @property
    def mcp_issuer(self) -> str:
        """Issuer của authorization server (RFC 8414): gốc của địa chỉ công khai."""
        return self.app_base_url.rstrip("/")

    @property
    def github_enabled(self) -> bool:
        return bool(self.github_client_id and self.github_client_secret.get_secret_value())

    @property
    def github_redirect_url(self) -> str:
        return (self.github_oauth_redirect_url
                or f"{self.app_base_url.rstrip('/')}/api/auth/github/callback")

    @property
    def github_app_enabled(self) -> bool:
        """Cài App cần cả đăng nhập GitHub (để xác minh installation thuộc người dùng)."""
        return bool(self.github_enabled and self.github_app_id and self.github_app_slug
                    and self.github_app_private_key.get_secret_value())

    @property
    def github_connect_enforced(self) -> bool:
        """Workspace phải kết nối GitHub trước khi thêm repo
        (docs/design/github-private-repos-plan.md). Bật khi đã cấu hình GitHub App, và luôn bật
        khi không chạy cục bộ: production thiếu cấu hình App thì chặn và báo lỗi, không quay về
        cách dán link cũ. Chỉ máy dev (localhost) chưa cấu hình App mới được thêm repo kiểu cũ."""
        return self.github_app_enabled or not self.is_local

    @property
    def local_scan_allowed(self) -> bool:
        """Quét thư mục trên máy chạy backend: chỉ khi bật `local_scan_enabled` và chạy cục bộ.
        Trên máy chủ, đường dẫn trỏ vào đĩa của máy chủ nên người dùng cuối không được dùng."""
        return self.local_scan_enabled and self.is_local

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())

    @property
    def google_redirect_url(self) -> str:
        return (self.google_oauth_redirect_url
                or f"{self.app_base_url.rstrip('/')}/api/auth/google/callback")

    @property
    def dev_fallback_active(self) -> bool:
        """Tài khoản test thay cho đăng nhập: chỉ khi bật `dev_auth_fallback` VÀ chạy cục bộ.
        Triển khai công khai mà quên tắt cờ vẫn không mở cửa (fail closed); `main.py` báo lỗi
        to ở log khi gặp cấu hình đó."""
        return self.dev_auth_fallback and self.is_local

    @property
    def is_local(self) -> bool:
        """Giao diện chạy trên máy cục bộ (app_base_url là localhost)."""
        host = urlsplit(self.app_base_url).hostname or ""
        return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".localhost")

    @property
    def docs_enabled(self) -> bool:
        """Có mở /docs và /openapi.json không (xem `api_docs_enabled`)."""
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.is_local


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
