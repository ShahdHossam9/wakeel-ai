"""التقسيم الهيكلي للنصوص القانونية العربية (Structural Legal Chunking).

يعالج هذا الملف مشكلة التقسيم العشوائي المذكورة في technical.md (القسم 3.3):
يقسم النص وفق البنية القانونية (قانون <- كتاب/باب <- فصل/فرع <- مادة <- فقرة)
بحيث لا تنقطع المادة القانونية من منتصفها أبداً، ويحتفظ بالـ metadata الهيكلية لكل مادة.
"""

from dataclasses import dataclass, field
import re
from backend.app.ingestion.cleaners import clean_legal_text
from backend.app.utils.arabic import extract_article_references, normalize_digits


@dataclass
class LegalStructuredChunk:
    """مقطع قانوني مهيكل يمثل مادة قانونية كاملة مع سياقها الهيكلي وإحالاتها."""

    article_number: str
    original_text: str
    part_title: str | None = None
    chapter_title: str | None = None
    referenced_articles: list[str] = field(default_factory=list)


_PART_HEADER_RE = re.compile(
    r"^\s*((?:الكتاب|الباب)\s+(?:الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)[^\n]*)$"
)
_CHAPTER_HEADER_RE = re.compile(
    r"^\s*((?:الفصل|الفرع|القسم)\s+(?:الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)[^\n]*)$"
)
_ARTICLE_HEADER_RE = re.compile(
    r"^\s*(?:مادة|المادة)\s*\(?\s*(\d+(?:\s*مكرر(?:\s*[أ-ي])?)?)\s*\)?\s*[:\-–—]?\s*(.*)$"
)


def chunk_legal_document_text(raw_text: str) -> list[LegalStructuredChunk]:
    """تقسيم نص تشريعي خام إلى مواد قانونية مهيكلة مع تتبع الباب والفصل الحاليين."""
    cleaned = clean_legal_text(raw_text)
    if not cleaned:
        return []

    lines = cleaned.split("\n")
    current_part: str | None = None
    current_chapter: str | None = None
    current_article_num: str | None = None
    current_article_lines: list[str] = []

    chunks: list[LegalStructuredChunk] = []

    def _flush_current_article() -> None:
        nonlocal current_article_num, current_article_lines
        if current_article_num is not None and current_article_lines:
            body = "\n".join(current_article_lines).strip()
            refs = extract_article_references(body, self_article_number=current_article_num)
            chunks.append(
                LegalStructuredChunk(
                    article_number=normalize_digits(current_article_num),
                    original_text=body,
                    part_title=current_part,
                    chapter_title=current_chapter,
                    referenced_articles=refs,
                )
            )
        current_article_num = None
        current_article_lines = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        part_match = _PART_HEADER_RE.match(stripped)
        if part_match:
            _flush_current_article()
            current_part = part_match.group(1).strip()
            current_chapter = None
            continue

        chapter_match = _CHAPTER_HEADER_RE.match(stripped)
        if chapter_match:
            _flush_current_article()
            current_chapter = chapter_match.group(1).strip()
            continue

        article_match = _ARTICLE_HEADER_RE.match(stripped)
        if article_match:
            _flush_current_article()
            current_article_num = re.sub(r"\s+", " ", article_match.group(1)).strip()
            first_line_rest = article_match.group(2).strip()
            if first_line_rest:
                current_article_lines.append(first_line_rest)
            continue

        if current_article_num is not None:
            current_article_lines.append(stripped)

    _flush_current_article()
    return chunks

