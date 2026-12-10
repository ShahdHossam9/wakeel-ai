"""تصدير مخططات البيانات لقاعدة بيانات القوانين."""

from backend.app.schemas.legal_schema import (
    CitationInfo,
    LegalArticleCreate,
    LegalArticleRead,
    LegalDocumentCreate,
    LegalDocumentRead,
    LegalSearchResponse,
    LegalSearchResultItem,
    ReferencedArticleSummary,
)

__all__ = [
    "LegalArticleCreate",
    "LegalArticleRead",
    "LegalDocumentCreate",
    "LegalDocumentRead",
    "CitationInfo",
    "LegalSearchResultItem",
    "LegalSearchResponse",
    "ReferencedArticleSummary",
]

