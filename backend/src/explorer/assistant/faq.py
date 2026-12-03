"""Trả lời dự phòng theo từ khoá, không cần AI.

Chạy khi chưa đặt khoá AI hoặc cuộc gọi AI lỗi, để khung chat vẫn dùng được. Chuẩn hoá chữ
không dấu để khách gõ có dấu hay không đều khớp.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from .knowledge import FaqEntry

_NON_WORD = re.compile(r"[^a-z0-9#+]+")


def normalize(text: str) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, ký tự lạ thành khoảng trắng."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return _NON_WORD.sub(" ", stripped.replace("đ", "d")).strip()


def match(question: str, entries: Sequence[FaqEntry]) -> FaqEntry | None:
    """Mục có nhiều từ khoá khớp nhất; hoà thì lấy mục đứng trước. Không khớp thì None.

    Từ khoá khớp theo từ nguyên (có khoảng trắng hai đầu) để "gia" không dính vào "giai".
    Cụm nhiều từ được tính theo số từ, nên "mien phi" nặng hơn từ lẻ "goi".
    """
    haystack = f" {normalize(question)} "
    best: FaqEntry | None = None
    best_score = 0
    for entry in entries:
        score = sum(len(keyword.split()) for keyword in entry.keywords
                    if f" {keyword} " in haystack)
        if score > best_score:
            best, best_score = entry, score
    return best
