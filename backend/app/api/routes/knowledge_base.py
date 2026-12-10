"""مسارات إدارة قاعدة معرفة القوانين والتشريعات والأحكام (Knowledge Base API)."""

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models.legal_db import LegalArticle, LegalDocument
from backend.app.schemas.legal_schema import (
    LegalArticleCreate,
    LegalArticleRead,
    LegalDocumentCreate,
    LegalDocumentRead,
)
from backend.app.services.knowledge_base_service import (
    add_or_amend_article,
    get_article_with_references,
    ingest_legal_document,
)

router = APIRouter(prefix="/knowledge-base", tags=["قاعدة بيانات القوانين (Knowledge Base)"])


@router.post(
    "/documents",
    response_model=LegalDocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="إضافة قانون أو حكم قضائي جديد مع مواده",
)
def create_document(
    payload: LegalDocumentCreate,
    db: Session = Depends(get_db),
) -> LegalDocumentRead:
    """إدخال وثيقة تشريعية أو حكم قضائي جديد مع حفظ الـ Metadata ومستوى الثقة (Source Tier)."""
    doc = ingest_legal_document(db, payload)
    count = db.scalar(
        select(func.count(LegalArticle.id)).where(LegalArticle.document_id == doc.id)
    )
    result = LegalDocumentRead.model_validate(doc)
    result.articles_count = count or 0
    return result


@router.get(
    "/documents",
    response_model=list[LegalDocumentRead],
    summary="استعراض القوانين والأحكام المسجلة في قاعدة المعرفة",
)
def list_documents(
    country: str | None = Query(default=None, description="فلترة حسب الدولة: EG | SA | AE"),
    doc_type: str | None = Query(default=None, description="نوع الوثيقة: law | decree | judgment..."),
    law_category: str | None = Query(default=None, description="التصنيف: مدني، تجاري، عمالي..."),
    db: Session = Depends(get_db),
) -> list[LegalDocumentRead]:
    """إرجاع قائمة التشريعات والأحكام المرتبة حسب مستوى الثقة (Source Tier) ثم سنة الإصدار."""
    stmt = select(LegalDocument).order_by(LegalDocument.source_tier.asc(), LegalDocument.year.desc())
    if country:
        stmt = stmt.where(LegalDocument.country == country.upper())
    if doc_type:
        stmt = stmt.where(LegalDocument.doc_type == doc_type)
    if law_category:
        stmt = stmt.where(LegalDocument.law_category == law_category)

    docs = db.scalars(stmt).all()
    output: list[LegalDocumentRead] = []
    for d in docs:
        count = db.scalar(
            select(func.count(LegalArticle.id)).where(
                LegalArticle.document_id == d.id,
                LegalArticle.is_current_version.is_(True),
            )
        )
        item = LegalDocumentRead.model_validate(d)
        item.articles_count = count or 0
        output.append(item)
    return output


@router.post(
    "/documents/{document_id}/articles",
    response_model=LegalArticleRead,
    status_code=status.HTTP_201_CREATED,
    summary="إضافة مادة جديدة أو تسجيل تعديل تشريعي لمادة قائمة (Versioning)",
)
def add_or_update_document_article(
    document_id: int,
    payload: LegalArticleCreate,
    db: Session = Depends(get_db),
) -> LegalArticleRead:
    """إضافة مادة أو تحديثها بنسخة جديدة مع الاحتفاظ بالنسخة التاريخية وتواريخ السريان."""
    doc = db.get(LegalDocument, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="الوثيقة القانونية غير موجودة")

    art = add_or_amend_article(
        db=db,
        document_id=document_id,
        payload=payload,
        default_effective_from=doc.effective_from,
        commit=True,
    )
    article_read = get_article_with_references(db, document_id, art.article_number)
    if article_read is None:
        raise HTTPException(status_code=500, detail="تعذر استرجاع المادة بعد الإضافة")
    return article_read


@router.get(
    "/documents/{document_id}/articles/{article_number}",
    response_model=LegalArticleRead,
    summary="استرجاع نص مادة قانونية (الحالية أو السارية في تاريخ محدد) مع المواد المحال إليها",
)
def get_article(
    document_id: int,
    article_number: str,
    as_of_date: date | None = Query(
        default=None, description="تاريخ الواقعة لاسترجاع النسخة السارية وقتها (YYYY-MM-DD)"
    ),
    db: Session = Depends(get_db),
) -> LegalArticleRead:
    """جلب نص المادة القانونية مع استرجاع تلقائي للمواد المرتبطة بها بالإحالة."""
    result = get_article_with_references(
        db=db,
        document_id=document_id,
        article_number=article_number,
        as_of_date=as_of_date,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="لم يتم العثور على المادة المطلوبة أو لا توجد نسخة سارية في هذا التاريخ",
        )
    return result

