"""Danh sách ngôn ngữ được phân tích, tra theo đuôi file. Thêm ngôn ngữ mới ở `LANGUAGES`."""

from __future__ import annotations

from .base import Language, SourceText
from .csharp import CSharpLanguage
from .go import GoLanguage
from .java import JavaLanguage
from .python import PythonLanguage
from .typescript import TypeScriptLanguage

LANGUAGES: tuple[Language, ...] = (PythonLanguage(), JavaLanguage(), TypeScriptLanguage(),
                                   CSharpLanguage(), GoLanguage())


def language_for(rel_path: str, languages: tuple[Language, ...] = LANGUAGES) -> Language | None:
    """Ngôn ngữ của file theo đuôi, hoặc None nếu không ngôn ngữ nào nhận."""
    for lang in languages:
        if rel_path.endswith(tuple(lang.extensions)):
            return lang
    return None


def config_language(file_name: str,
                    languages: tuple[Language, ...] = LANGUAGES) -> Language | None:
    """Ngôn ngữ cần đọc file cấu hình này (ví dụ `tsconfig.json` cho TS/JS), hoặc None.

    Không nằm trong `Language` vì đa số ngôn ngữ không cần: ngôn ngữ nào cần thì có thêm
    method `is_config(file_name) -> bool`. File cấu hình được đưa vào `contribute` cùng mã
    nguồn, ngôn ngữ tự tách ra.
    """
    for lang in languages:
        is_config = getattr(lang, "is_config", None)
        if is_config is not None and is_config(file_name):
            return lang
    return None


__all__ = ["LANGUAGES", "CSharpLanguage", "GoLanguage", "JavaLanguage", "Language",
           "PythonLanguage", "SourceText",
           "TypeScriptLanguage", "config_language", "language_for"]
