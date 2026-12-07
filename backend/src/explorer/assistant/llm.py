"""Gọi API DeepSeek (định dạng OpenAI, `POST /chat/completions`) bằng httpx.

Tài liệu: https://api-docs.deepseek.com/. Dùng httpx sẵn có của dự án nên không thêm thư viện.
Tắt chế độ "suy nghĩ" của mô hình (mặc định bật) vì trả lời tư vấn ngắn không cần, và để nhanh
hơn, rẻ hơn.

Khoá API chỉ nằm trong header gửi đi; không bao giờ đưa vào log hay thông báo lỗi. Lỗi chỉ để
lại `reason` ngắn (mã HTTP, loại lỗi), không chép nội dung câu hỏi hay phản hồi.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

from ..core.config import Settings


@dataclass(frozen=True, slots=True)
class Turn:
    """Một lượt hội thoại do giao diện gửi lên."""

    role: Literal["user", "assistant"]
    content: str


class AssistantUnavailableError(Exception):
    """AI không trả lời được (mạng, hết tiền, quá tải, phản hồi hỏng); bên gọi dùng FAQ thay."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Llm(Protocol):
    def complete(self, system: str, turns: Sequence[Turn]) -> str: ...


class DeepSeekLlm:
    """Endpoint chat là hàm đồng bộ, chạy trong thread pool của Starlette (mặc định 40 luồng).
    Mỗi lượt gọi giữ một luồng tới `timeout` giây, nên số lượt gọi cùng lúc có trần
    `max_concurrent`: vượt trần thì không chờ mà báo bận ngay, bên gọi trả lời bằng FAQ."""

    def __init__(self, *, api_key: str, base_url: str, model: str, max_tokens: int,
                 timeout: float, max_concurrent: int = 4) -> None:
        self._key = api_key
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._max_tokens = max_tokens
        self._timeout = httpx.Timeout(timeout, connect=5.0)
        self._slots = threading.BoundedSemaphore(max(1, max_concurrent))

    def complete(self, system: str, turns: Sequence[Turn]) -> str:
        if not self._slots.acquire(blocking=False):
            raise AssistantUnavailableError("busy")
        try:
            return self._complete(system, turns)
        finally:
            self._slots.release()

    def _complete(self, system: str, turns: Sequence[Turn]) -> str:
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system},
                         *({"role": t.role, "content": t.content} for t in turns)],
            "thinking": {"type": "disabled"},
            "max_tokens": self._max_tokens,
            "temperature": 0.3,
            "stream": False,
        }
        try:
            res = httpx.post(self._url, json=payload, timeout=self._timeout,
                             headers={"Authorization": f"Bearer {self._key}"})
        except httpx.HTTPError as exc:
            raise AssistantUnavailableError(type(exc).__name__) from None
        if res.status_code != 200:
            # 401 sai khoá, 402 hết số dư, 429 quá tải, 5xx lỗi phía DeepSeek.
            raise AssistantUnavailableError(f"http_{res.status_code}")
        try:
            choice = res.json()["choices"][0]
            text = choice["message"]["content"]
            finish = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError):
            raise AssistantUnavailableError("bad_response") from None
        if finish == "content_filter" or not isinstance(text, str) or not text.strip():
            raise AssistantUnavailableError("empty")
        return text.strip()


def make_llm(settings: Settings) -> Llm | None:
    """None khi tắt trợ lý hoặc chưa đặt khoá: lúc đó chỉ dùng FAQ."""
    key = settings.deepseek_api_key.get_secret_value()
    if not settings.assistant_enabled or not key:
        return None
    return DeepSeekLlm(
        api_key=key,
        base_url=settings.deepseek_base_url,
        model=settings.assistant_model,
        max_tokens=settings.assistant_max_output_tokens,
        timeout=settings.assistant_timeout_seconds,
        max_concurrent=settings.assistant_max_concurrent,
    )
