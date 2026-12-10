"""أدوات مساعدة لمعالجة النصوص القانونية العربية."""

from backend.app.utils.arabic import (
    extract_article_references,
    normalize_arabic_text,
    normalize_digits,
)

__all__ = [
    "normalize_arabic_text",
    "normalize_digits",
    "extract_article_references",
]

