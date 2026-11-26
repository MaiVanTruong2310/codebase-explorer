"""Loại node định nghĩa dùng chung cho mọi ngôn ngữ.

Interface, enum, record của Java được gộp vào CLASS (xem plan đa ngôn ngữ, quyết định D2).
"""

from __future__ import annotations

CLASS = "class"
FUNCTION = "function"
METHOD = "method"
DEFINITION_KINDS = (CLASS, FUNCTION, METHOD)
