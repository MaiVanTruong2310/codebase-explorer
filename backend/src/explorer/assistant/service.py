"""Ghép tài liệu, AI và FAQ thành một câu trả lời cho khách."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ..billing.pricing import PriceTable
from . import faq
from .knowledge import NO_MATCH_ANSWER, STARTER_QUESTIONS, faq_entries, system_prompt
from .llm import AssistantUnavailableError, Llm, Turn

log = logging.getLogger(__name__)

# Giới hạn đầu vào: khách chỉ cần vài lượt gần nhất; trần này cũng chặn việc nhồi lời nhắc dài.
MAX_TURNS = 12
MAX_TURN_CHARS = 600
# Trần độ dài câu trả lời gửi về giao diện.
MAX_REPLY_CHARS = 1_500


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    # "ai": do mô hình trả lời; "faq": lấy từ tài liệu theo từ khoá (chưa có khoá AI hoặc AI lỗi).
    source: Literal["ai", "faq"]
    suggestions: tuple[str, ...] = ()


def answer(turns: Sequence[Turn], prices: PriceTable, llm: Llm | None) -> Reply:
    """`turns` không rỗng và lượt cuối là của khách (router đã kiểm tra)."""
    recent = list(turns)[-MAX_TURNS:]
    if llm is not None:
        try:
            text = llm.complete(system_prompt(prices), recent)
            return Reply(text[:MAX_REPLY_CHARS], "ai")
        except AssistantUnavailableError as exc:
            # Chỉ ghi lý do ngắn, không ghi nội dung hội thoại.
            log.warning("Trợ lý AI không trả lời được (%s), dùng câu trả lời dự phòng", exc.reason)
    entry = faq.match(recent[-1].content, faq_entries(prices))
    if entry is None:
        return Reply(NO_MATCH_ANSWER, "faq", STARTER_QUESTIONS)
    return Reply(entry.answer, "faq", entry.followups)
