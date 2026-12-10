"""تصدير خدمات قاعدة المعرفة القانونية."""

from backend.app.services.knowledge_base_service import (
    add_or_amend_article,
    get_article_with_references,
    ingest_legal_document,
    search_legal_database,
    verify_citation_exists,
)

__all__ = [
    "ingest_legal_document",
    "add_or_amend_article",
    "get_article_with_references",
    "search_legal_database",
    "verify_citation_exists",
]

