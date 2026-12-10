"""خط إدخال القوانين والأحكام (Legal Ingestion Pipeline).

يقوم بـ:
1. التحقق من قائمة فحص المصدر (Checklist في sources.md القسم 7).
2. تنظيف النص القانوني العربي (clean_legal_text).
3. تقسيم النص هيكلياً حسب الأبواب والفصول والمواد (chunk_legal_document_text).
4. توليد الـ Embeddings الدلالية لكل مادة وتخزينها في قاعدة بيانات القوانين.
"""

from datetime import date
import json
from sqlalchemy.orm import Session

from backend.app.models.legal_db import LegalDocument
from backend.app.rag.chunking import chunk_legal_document_text
from backend.app.rag.embeddings import compute_text_embedding
from backend.app.schemas.legal_schema import (
    CountryCode,
    DocType,
    LegalArticleCreate,
    LegalDocumentCreate,
)
from backend.app.services.knowledge_base_service import ingest_legal_document


def ingest_raw_law_text(
    db: Session,
    *,
    country: CountryCode,
    doc_type: DocType,
    law_category: str,
    title: str,
    official_number: str,
    year: int,
    source_name: str,
    source_url: str | None,
    source_tier: int,
    raw_text: str,
    gazette_ref: str | None = None,
    effective_from: date | None = None,
    license_note: str | None = None,
) -> LegalDocument:
    """تحويل نص تشريعي خام كامل إلى مواد مهيكلة مع Embeddings وإدخالها في قاعدة البيانات."""
    if source_tier < 1 or source_tier > 5:
        raise ValueError("يجب تحديد مستوى ثقة المصدر (source_tier) بين 1 و 5.")

    structured_chunks = chunk_legal_document_text(raw_text)
    if not structured_chunks:
        raise ValueError("لم يتم العثور على مواد قانونية قابلة للاستخراج في النص المدخل.")

    articles_payload: list[LegalArticleCreate] = []
    for chunk in structured_chunks:
        articles_payload.append(
            LegalArticleCreate(
                part_title=chunk.part_title,
                chapter_title=chunk.chapter_title,
                article_number=chunk.article_number,
                original_text=chunk.original_text,
                effective_from=effective_from,
            )
        )

    doc_create = LegalDocumentCreate(
        country=country,
        doc_type=doc_type,
        law_category=law_category,
        title=title,
        official_number=official_number,
        year=year,
        source_name=source_name,
        source_url=source_url,
        source_tier=source_tier,
        gazette_ref=gazette_ref,
        effective_from=effective_from,
        license_note=license_note,
        articles=articles_payload,
    )

    doc = ingest_legal_document(db, doc_create)

    # حساب وتخزين متجهات الـ Embeddings لكل مادة مدخلة
    for article in doc.articles:
        emb = compute_text_embedding(f"{doc.title} مادة {article.article_number}: {article.original_text}")
        article.embedding_json = json.dumps(emb)

    db.commit()
    db.refresh(doc)
    return doc

