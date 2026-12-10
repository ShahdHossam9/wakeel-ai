"""إدارة تتبع النسخ التشريعية والتعديلات الزمنية على القوانين والمواد (Versioning)."""

from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.legal_db import LegalArticle
from backend.app.schemas.legal_schema import LegalArticleCreate
from backend.app.services.knowledge_base_service import add_or_amend_article
from backend.app.utils.arabic import normalize_digits


def get_article_version_history(
    db: Session,
    document_id: int,
    article_number: str,
) -> list[LegalArticle]:
    """إرجاع السجل التاريخي الكامل لجميع نسخ المادة القانونية (من الأقدم للأحدث)."""
    clean_num = normalize_digits(article_number.strip())
    stmt = (
        select(LegalArticle)
        .where(
            LegalArticle.document_id == document_id,
            LegalArticle.article_number == clean_num,
        )
        .order_by(LegalArticle.version_number.asc())
    )
    return list(db.scalars(stmt).all())


def apply_legislative_amendment(
    db: Session,
    *,
    document_id: int,
    article_number: str,
    new_text: str,
    effective_from: date,
    amendment_law_ref: str,
    legal_principle: str | None = None,
) -> LegalArticle:
    """تطبيق تعديل تشريعي جديد على مادة قائمة مع إغلاق فترة سريان النسخة السابقة تلقائياً."""
    payload = LegalArticleCreate(
        article_number=article_number,
        original_text=new_text,
        effective_from=effective_from,
        amendment_note=amendment_law_ref,
        legal_principle=legal_principle,
    )
    return add_or_amend_article(
        db=db,
        document_id=document_id,
        payload=payload,
        default_effective_from=effective_from,
        commit=True,
    )

