"""Bộ gửi email. Hai bản:

- `LogMailer` ("log"): không gửi. Trên máy cục bộ ghi cả nội dung (có link) ra log để bấm thử;
  khi chạy ở nơi khác chỉ ghi cảnh báo "chưa gửi" và không ghi nội dung, vì link chứa token
  dùng được để xác minh hay đặt lại mật khẩu. Giữ thư đã "gửi" trong `outbox` cho test.
- `ResendMailer` ("resend"): gọi API HTTP của Resend (https://resend.com/docs/api-reference).
  Dùng HTTP thay SMTP vì Railway chặn cổng SMTP ra ngoài ở gói thấp, và không cần thêm thư
  viện (httpx đã có).

`send` trả True/False, không ném lỗi: gửi thư hỏng không được làm hỏng thao tác chính (tạo
lời mời vẫn thành công, admin vẫn có link để tự gửi). Không ghi khoá API hay nội dung thư
vào log ở bản "resend".
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import SecretStr

from ..core.config import Settings

log = logging.getLogger(__name__)
RESEND_URL = "https://api.resend.com/emails"
# Số thư LogMailer giữ lại cho test; bản chạy lâu không để danh sách (có token trong link) phình
# mãi trong bộ nhớ.
OUTBOX_LIMIT = 200
# Lỗi tạm thời đáng thử lại một lần: quá tốc độ (429) và lỗi phía Resend (5xx). Lỗi khác (sai
# khoá, tên miền chưa xác minh, người nhận bị từ chối) thử lại cũng không đổi.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAY_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class MailMessage:
    to: str
    subject: str
    text: str
    html: str
    # Nhãn để thống kê / tìm trong log, không chứa dữ liệu cá nhân (ví dụ "verify_email").
    kind: str = "generic"


class Mailer(Protocol):
    def send(self, message: MailMessage) -> bool: ...


@dataclass
class LogMailer:
    """Không gửi thư. `show_content`: ghi cả nội dung ra log (chỉ nên bật ở máy cục bộ)."""

    show_content: bool = False
    outbox: list[MailMessage] = field(default_factory=list)

    def send(self, message: MailMessage) -> bool:
        self.outbox.append(message)
        del self.outbox[:-OUTBOX_LIMIT]
        if self.show_content:
            log.info("[email:%s] tới %s | %s\n%s", message.kind, message.to, message.subject,
                     message.text)
        else:
            log.warning("[email:%s] CHƯA GỬI: EMAIL_BACKEND=log. Đặt EMAIL_BACKEND=resend và "
                        "RESEND_API_KEY để gửi thật.", message.kind)
        return True


class ResendMailer:
    def __init__(self, api_key: SecretStr, sender: str,
                 transport: httpx.BaseTransport | None = None) -> None:
        self._key = api_key
        self._sender = sender
        self._transport = transport

    def send(self, message: MailMessage) -> bool:
        payload = {"from": self._sender, "to": [message.to], "subject": message.subject,
                   "text": message.text, "html": message.html,
                   "tags": [{"name": "kind", "value": message.kind}]}
        # Cùng một khoá cho cả hai lần gọi: nếu lần đầu Resend đã nhận mà phản hồi bị mất, lần
        # thử lại không gửi trùng thư.
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}",
                   "Idempotency-Key": str(uuid.uuid4())}
        for attempt in (1, 2):
            try:
                with httpx.Client(transport=self._transport, timeout=10.0) as http:
                    res = http.post(RESEND_URL, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                log.error("[email:%s] không gọi được Resend (lần %d): %s", message.kind,
                          attempt, type(exc).__name__)
            else:
                if res.status_code < 300:
                    return True
                # Thân lỗi của Resend chỉ mô tả lỗi (tên miền chưa xác minh, sai khoá...),
                # không chứa khoá; cắt ngắn để log gọn.
                log.error("[email:%s] Resend trả %s (lần %d): %s", message.kind,
                          res.status_code, attempt, res.text[:300])
                if res.status_code not in RETRY_STATUSES:
                    return False
            if attempt == 1:
                time.sleep(RETRY_DELAY_SECONDS)
        return False


def make_mailer(settings: Settings) -> Mailer:
    if settings.email_backend == "resend":
        if not settings.resend_api_key.get_secret_value():
            raise RuntimeError("EMAIL_BACKEND=resend nhưng chưa đặt RESEND_API_KEY")
        return ResendMailer(settings.resend_api_key, settings.email_from)
    if settings.email_backend != "log":
        raise RuntimeError(f"EMAIL_BACKEND không hợp lệ: {settings.email_backend!r}")
    # Nội dung thư có link chứa token: chỉ in ra log khi chạy trên máy cục bộ.
    return LogMailer(show_content=settings.is_local)
