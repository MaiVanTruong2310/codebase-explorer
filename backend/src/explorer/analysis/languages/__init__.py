"""Danh sách ngôn ngữ được phân tích, tra theo đuôi file. Thêm ngôn ngữ mới ở `LANGUAGES`."""

from __future__ import annotations

from .base import Language, SourceText
from .java import JavaLanguage
from .python import PythonLanguage

LANGUAGES: tuple[Language, ...] = (PythonLanguage(), JavaLanguage())


def language_for(rel_path: str, languages: tuple[Language, ...] = LANGUAGES) -> Language | None:
    """Ngôn ngữ của file theo đuôi, hoặc None nếu không ngôn ngữ nào nhận."""
    for lang in languages:
        if rel_path.endswith(tuple(lang.extensions)):
            return lang
    return None


__all__ = ["LANGUAGES", "JavaLanguage", "Language", "PythonLanguage", "SourceText",
           "language_for"]
