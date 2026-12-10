"""تصدير نماذج قاعدة بيانات القوانين والتشريعات."""

from backend.app.models.legal_db import ArticleReference, LegalArticle, LegalDocument

__all__ = ["LegalDocument", "LegalArticle", "ArticleReference"]

