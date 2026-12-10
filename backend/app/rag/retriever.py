"""المسترجع الهجين للقوانين والأحكام (Hybrid Legal Retriever: Dense + Sparse/Lexical + Source Tier)."""

from datetime import date
import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.legal_db import LegalArticle, LegalDocument
from backend.app.rag.embeddings import compute_text_embedding, cosine_similarity
from backend.app.schemas.legal_schema import (
    CitationInfo,
    LegalSearchResultItem,
    ReferencedArticleSummary,
)
from backend.app.utils.arabic import normalize_arabic_text

_ARABIC_STOPWORDS = {
    "في", "من", "الي", "علي", "عن", "مع", "هل", "ما", "ماذا", "كيف", "متي",
    "هي", "هو", "هم", "هذا", "هذه", "ذلك", "تلك", "الذي", "التي", "الذين",
    "ان", "كان", "كانت", "يكون", "تكون", "قد", "لقد", "لا", "لم", "لن",
    "او", "ام", "ثم", "بل", "كل", "بعض", "غير", "بين", "بعد", "قبل",
    "تحت", "فوق", "عند", "لدى", "لدي", "اي", "ايه", "لو", "انا", "عايز",
    "ينفع", "ممكن", "قانون", "القانون", "ماده", "الماده", "حكم", "الحكم",
}


def retrieve_hybrid_candidates(
    db: Session,
    query: str,
    *,
    country: str | None = None,
    law_category: str | None = None,
    doc_type: str | None = None,
    as_of_date: date | None = None,
    max_source_tier: int = 4,
    top_k: int = 8,
) -> list[LegalSearchResultItem]:
    """استرجاع المواد القانونية المرشحة بالجمع بين التشابه الدلالي (Embeddings) والتطابق اللفظي ومستوى الثقة."""
    norm_query = normalize_arabic_text(query)
    query_tokens = [
        t for t in norm_query.split() if len(t) >= 2 and t not in _ARABIC_STOPWORDS
    ]
    query_emb = compute_text_embedding(query)

    stmt = (
        select(LegalArticle, LegalDocument)
        .join(LegalDocument, LegalArticle.document_id == LegalDocument.id)
        .where(LegalDocument.source_tier <= max_source_tier)
    )
    if country:
        stmt = stmt.where(LegalDocument.country == country.upper())
    if law_category:
        stmt = stmt.where(LegalDocument.law_category == law_category)
    if doc_type:
        stmt = stmt.where(LegalDocument.doc_type == doc_type)

    rows = db.execute(stmt).all()
    candidates: list[LegalSearchResultItem] = []

    for article, doc in rows:
        # 1. فلترة الصلاحية الزمنية للمادة (technical.md 1.2)
        if as_of_date is not None:
            starts_ok = article.effective_from is None or article.effective_from <= as_of_date
            ends_ok = article.effective_to is None or article.effective_to > as_of_date
            if not (starts_ok and ends_ok):
                continue
        else:
            if not article.is_current_version:
                continue

        # 2. حساب التشابه الدلالي (Dense Score)
        if article.embedding_json:
            try:
                art_emb = json.loads(article.embedding_json)
            except ValueError:
                art_emb = compute_text_embedding(article.original_text)
        else:
            art_emb = compute_text_embedding(
                f"{doc.title} {article.legal_principle or ''} {article.original_text}"
            )
        dense_score = cosine_similarity(query_emb, art_emb)

        # 3. حساب التطابق اللفظي/المفتاحي العربي المطبّع (Sparse Score)
        haystack = " ".join(
            filter(
                None,
                [
                    article.normalized_text,
                    normalize_arabic_text(article.legal_principle or ""),
                    normalize_arabic_text(doc.title),
                    normalize_arabic_text(article.keywords_json or ""),
                ],
            )
        )
        matched = 0.0
        for tok in query_tokens:
            if tok in haystack:
                matched += 1.0
            elif len(tok) >= 4 and tok[:4] in haystack:
                matched += 0.65

        if article.article_number in query_tokens:
            matched += 1.5

        sparse_score = min(1.0, matched / max(1, len(query_tokens))) if query_tokens else 0.0

        # تجاهل المواد التي لا يوجد لها أي ارتباط لفظي أو دلالي حقيقي
        if sparse_score == 0.0 and dense_score < 0.35:
            continue

        # 4. دمج الدرجتين (Hybrid Score) مع مكافأة مستوى ثقة المصدر الرسمي (Tier 1..4)
        tier_boost = max(0.0, (5 - doc.source_tier) * 0.03)
        hybrid_score = min(1.0, (0.55 * sparse_score) + (0.45 * dense_score) + tier_boost)

        linked = _load_linked_articles(db, article)
        citation = CitationInfo(
            document_id=doc.id,
            article_id=article.id,
            country=doc.country,
            doc_type=doc.doc_type,
            law_title=doc.title,
            official_number=doc.official_number,
            year=doc.year,
            article_number=article.article_number,
            version_number=article.version_number,
            is_current_version=article.is_current_version,
            effective_from=article.effective_from,
            effective_to=article.effective_to,
            source_name=doc.source_name,
            source_url=doc.source_url,
            source_tier=doc.source_tier,
            gazette_ref=doc.gazette_ref,
            court_name=doc.court_name,
        )
        candidates.append(
            LegalSearchResultItem(
                score=round(hybrid_score, 4),
                article_text=article.original_text,
                legal_principle=article.legal_principle,
                citation=citation,
                linked_articles=linked,
            )
        )

    candidates.sort(key=lambda c: (-c.score, c.citation.source_tier))
    return candidates[:top_k]


def _load_linked_articles(
    db: Session, article: LegalArticle
) -> list[ReferencedArticleSummary]:
    """استرجاع نصوص المواد المرتبطة بالإحالة داخل نفس القانون."""
    linked: list[ReferencedArticleSummary] = []
    for ref in article.outgoing_references:
        target_text: str | None = None
        target_id = ref.target_article_id
        if target_id is not None:
            target_art = db.get(LegalArticle, target_id)
            if target_art is not None:
                target_text = target_art.original_text
        linked.append(
            ReferencedArticleSummary(
                article_id=target_id,
                article_number=ref.target_article_number,
                original_text=target_text,
                reference_type=ref.reference_type,
            )
        )
    return linked

