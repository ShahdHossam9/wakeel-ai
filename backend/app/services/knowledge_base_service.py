"""خدمة إدارة قاعدة بيانات القوانين والتشريعات والأحكام (Knowledge Base Service).

تتضمن هذه الخدمة:
1. إدخال القوانين والمواد مع تطبيع النص العربي تلقائياً.
2. تتبع نسخ المواد القانونية (Versioning) عند التعديل وفلترة البحث حسب تاريخ الواقعة (as_of_date).
3. استخراج وربط الإحالات بين المواد القانونية (Cross-References) واسترجاعها تلقائياً.
4. تطبيق ترتيب الثقة في المصادر (Source Hierarchy Tier 1..5 من sources.md) واستبعاد المصادر غير الرسمية من الاستشهاد.
5. التحقق الصارم من وجود المواد المستشهد بها (Citation Verification - technical.md 1.1).
"""

from datetime import date, datetime, timezone
import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models.legal_db import ArticleReference, LegalArticle, LegalDocument
from backend.app.schemas.legal_schema import (
    CitationInfo,
    LegalArticleCreate,
    LegalArticleRead,
    LegalDocumentCreate,
    LegalSearchResponse,
    LegalSearchResultItem,
    ReferencedArticleSummary,
)
from backend.app.utils.arabic import (
    extract_article_references,
    normalize_arabic_text,
    normalize_digits,
)


def ingest_legal_document(db: Session, payload: LegalDocumentCreate) -> LegalDocument:
    """إدخال وثيقة قانونية جديدة (قانون، مرسوم، لائحة، حكم، مبدأ) مع جميع موادها وإحالاتها."""
    doc = LegalDocument(
        country=payload.country,
        doc_type=payload.doc_type,
        law_category=payload.law_category,
        title=payload.title.strip(),
        official_number=normalize_digits(payload.official_number.strip()),
        year=payload.year,
        court_name=payload.court_name,
        source_name=payload.source_name.strip(),
        source_url=payload.source_url,
        source_tier=payload.source_tier,
        gazette_ref=payload.gazette_ref,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        status=payload.status,
        retrieved_at=payload.retrieved_at or datetime.now(timezone.utc).date(),
        license_note=payload.license_note,
    )
    db.add(doc)
    db.flush()

    for art_payload in payload.articles:
        add_or_amend_article(
            db=db,
            document_id=doc.id,
            payload=art_payload,
            default_effective_from=doc.effective_from,
            commit=False,
        )

    # ربط الإحالات بمعرّفات المواد الفعلية بعد إدخال كل مواد القانون
    _resolve_document_article_references(db, doc.id)
    db.commit()
    db.refresh(doc)
    return doc


def add_or_amend_article(
    db: Session,
    document_id: int,
    payload: LegalArticleCreate,
    *,
    default_effective_from: date | None = None,
    commit: bool = True,
) -> LegalArticle:
    """إضافة مادة جديدة أو تسجيل تعديل تشريعي لمادة قائمة مع حفظ النسخة التاريخية."""
    clean_num = normalize_digits(payload.article_number.strip())
    norm_text = normalize_arabic_text(payload.original_text)
    eff_from = payload.effective_from or default_effective_from

    # التحقق مما إذا كانت هناك نسخة سارية حالياً لنفس رقم المادة في نفس القانون
    existing_stmt = (
        select(LegalArticle)
        .where(
            LegalArticle.document_id == document_id,
            LegalArticle.article_number == clean_num,
            LegalArticle.is_current_version.is_(True),
        )
        .order_by(LegalArticle.version_number.desc())
    )
    current_article = db.scalars(existing_stmt).first()

    next_version = 1
    if current_article is not None:
        next_version = current_article.version_number + 1
        current_article.is_current_version = False
        if current_article.effective_to is None and eff_from is not None:
            current_article.effective_to = eff_from

    new_article = LegalArticle(
        document_id=document_id,
        part_title=payload.part_title,
        chapter_title=payload.chapter_title,
        article_number=clean_num,
        version_number=next_version,
        is_current_version= payload.effective_to is None,
        effective_from=eff_from,
        effective_to=payload.effective_to,
        amendment_note=payload.amendment_note,
        original_text=payload.original_text.strip(),
        normalized_text=norm_text,
        legal_principle=payload.legal_principle,
        keywords_json=json.dumps(payload.keywords, ensure_ascii=False) if payload.keywords else None,
    )
    db.add(new_article)
    db.flush()

    # استخراج الإحالات للمواد الأخرى تلقائياً (technical.md 3.4)
    ref_numbers = extract_article_references(
        payload.original_text, self_article_number=clean_num
    )
    for target_num in ref_numbers:
        ref = ArticleReference(
            document_id=document_id,
            source_article_id=new_article.id,
            target_article_number=target_num,
            reference_type="cross_reference",
        )
        db.add(ref)

    if commit:
        _resolve_document_article_references(db, document_id)
        db.commit()
        db.refresh(new_article)

    return new_article


def _resolve_document_article_references(db: Session, document_id: int) -> None:
    """ربط أرقام المواد المحال إليها بمعرّفاتها (target_article_id) داخل نفس الوثيقة القانونية."""
    articles = db.scalars(
        select(LegalArticle).where(
            LegalArticle.document_id == document_id,
            LegalArticle.is_current_version.is_(True),
        )
    ).all()
    num_to_id = {a.article_number: a.id for a in articles}

    refs = db.scalars(
        select(ArticleReference).where(ArticleReference.document_id == document_id)
    ).all()
    for ref in refs:
        if ref.target_article_number in num_to_id:
            ref.target_article_id = num_to_id[ref.target_article_number]


def get_article_with_references(
    db: Session,
    document_id: int,
    article_number: str,
    *,
    as_of_date: date | None = None,
) -> LegalArticleRead | None:
    """استرجاع مادة قانونية (سواء النسخة الحالية أو السارية وقت الواقعة) مع المواد المحال إليها تلقائياً."""
    clean_num = normalize_digits(article_number.strip())
    stmt = select(LegalArticle).where(
        LegalArticle.document_id == document_id,
        LegalArticle.article_number == clean_num,
    )

    candidates = db.scalars(stmt.order_by(LegalArticle.version_number.desc())).all()
    if not candidates:
        return None

    chosen: LegalArticle | None = None
    if as_of_date is not None:
        for art in candidates:
            starts_ok = art.effective_from is None or art.effective_from <= as_of_date
            ends_ok = art.effective_to is None or art.effective_to > as_of_date
            if starts_ok and ends_ok:
                chosen = art
                break
    else:
        for art in candidates:
            if art.is_current_version:
                chosen = art
                break
        if chosen is None:
            chosen = candidates[0]

    if chosen is None:
        return None

    linked_summaries = _fetch_linked_articles(db, chosen)
    return LegalArticleRead(
        id=chosen.id,
        document_id=chosen.document_id,
        part_title=chosen.part_title,
        chapter_title=chosen.chapter_title,
        article_number=chosen.article_number,
        version_number=chosen.version_number,
        is_current_version=chosen.is_current_version,
        effective_from=chosen.effective_from,
        effective_to=chosen.effective_to,
        amendment_note=chosen.amendment_note,
        original_text=chosen.original_text,
        legal_principle=chosen.legal_principle,
        referenced_articles=linked_summaries,
    )


def _fetch_linked_articles(
    db: Session, article: LegalArticle
) -> list[ReferencedArticleSummary]:
    """جلب نصوص المواد المحال إليها داخل المادة لضمان اكتمال السياق القانوني."""
    summaries: list[ReferencedArticleSummary] = []
    for ref in article.outgoing_references:
        target_text: str | None = None
        target_id = ref.target_article_id
        if target_id is not None:
            target_art = db.get(LegalArticle, target_id)
            if target_art is not None:
                target_text = target_art.original_text
        else:
            target_art = db.scalars(
                select(LegalArticle).where(
                    LegalArticle.document_id == article.document_id,
                    LegalArticle.article_number == ref.target_article_number,
                    LegalArticle.is_current_version.is_(True),
                )
            ).first()
            if target_art is not None:
                target_id = target_art.id
                target_text = target_art.original_text

        summaries.append(
            ReferencedArticleSummary(
                article_id=target_id,
                article_number=ref.target_article_number,
                original_text=target_text,
                reference_type=ref.reference_type,
            )
        )
    return summaries


def search_legal_database(
    db: Session,
    query: str,
    *,
    country: str | None = None,
    law_category: str | None = None,
    doc_type: str | None = None,
    as_of_date: date | None = None,
    max_source_tier: int = 4,
    top_k: int = 5,
) -> LegalSearchResponse:
    """بحث قانوني في قاعدة بيانات القوانين مع مراعاة التطبيع العربي، تاريخ السريان، ومستوى الثقة (Source Tier)."""
    normalized_q = normalize_arabic_text(query)
    query_tokens = [tok for tok in normalized_q.split() if len(tok) >= 2]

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

    scored_items: list[LegalSearchResultItem] = []
    seen_law_art_tiers: dict[tuple[str, str, int, str], list[tuple[int, str, str]]] = {}

    for article, doc in rows:
        # فلترة حسب تاريخ السريان (technical.md 1.2)
        if as_of_date is not None:
            starts_ok = article.effective_from is None or article.effective_from <= as_of_date
            ends_ok = article.effective_to is None or article.effective_to > as_of_date
            if not (starts_ok and ends_ok):
                continue
        else:
            if not article.is_current_version:
                continue

        # حساب التطابق النصي والدلالي المبدئي + وزن مستوى الثقة (Source Tier)
        score = _score_article_match(normalized_q, query_tokens, article, doc)
        if score <= 0:
            continue

        key = (doc.country, doc.official_number, doc.year, article.article_number)
        seen_law_art_tiers.setdefault(key, []).append(
            (doc.source_tier, doc.source_name, article.normalized_text)
        )

        linked = _fetch_linked_articles(db, article)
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
        scored_items.append(
            LegalSearchResultItem(
                score=round(score, 4),
                article_text=article.original_text,
                legal_principle=article.legal_principle,
                citation=citation,
                linked_articles=linked,
            )
        )

    # ترتيب النتائج حسب الدرجة ثم أفضلية المصدر (Tier 1 أولاً)
    scored_items.sort(key=lambda item: (-item.score, item.citation.source_tier))

    # فحص التعارض بين المصادر لنفس المادة (sources.md القسم 4)
    conflict_warning = _detect_source_conflicts(seen_law_art_tiers)

    top_results = scored_items[:top_k]
    return LegalSearchResponse(
        query=query,
        normalized_query=normalized_q,
        total_results=len(top_results),
        has_sufficient_sources=len(top_results) > 0,
        conflict_warning=conflict_warning,
        disclaimer=settings.legal_disclaimer,
        results=top_results,
    )


def _score_article_match(
    normalized_query: str,
    query_tokens: list[str],
    article: LegalArticle,
    doc: LegalDocument,
) -> float:
    """حساب درجة ارتباط المادة بالسؤال مع تعزيز المصادر الأعلى ثقة (Tier 1 > Tier 2 > Tier 3)."""
    if not query_tokens:
        return 0.0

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

    matched_tokens = 0
    for token in query_tokens:
        if token in haystack:
            matched_tokens += 1
        elif len(token) >= 4 and token[:4] in haystack:
            matched_tokens += 0.6

    # التحقق من ذكر رقم المادة مباشرة في السؤال
    if article.article_number in query_tokens:
        matched_tokens += 1.5

    if matched_tokens == 0:
        return 0.0

    lexical_ratio = matched_tokens / len(query_tokens)
    phrase_bonus = 0.25 if normalized_query in haystack else 0.0
    # مكافأة مستوى ثقة المصدر (Tier 1 يحصل على أعلى أولوية)
    tier_bonus = max(0, (5 - doc.source_tier)) * 0.04

    return min(1.0, lexical_ratio + phrase_bonus + tier_bonus)


def _detect_source_conflicts(
    seen_law_art_tiers: dict[tuple[str, str, int, str], list[tuple[int, str, str]]],
) -> str | None:
    """اكتشاف أي تعارض في نص نفس المادة بين مصدرين بمستويات ثقة مختلفة (sources.md القسم 4)."""
    for (country, law_num, year, art_num), entries in seen_law_art_tiers.items():
        if len(entries) > 1:
            unique_texts = {e[2] for e in entries}
            if len(unique_texts) > 1:
                entries_sorted = sorted(entries, key=lambda x: x[0])
                best_tier, best_source, _ = entries_sorted[0]
                return (
                    f"تنبيه تعارض مصادر: وُجد اختلاف في نص المادة ({art_num}) من التشريع رقم ({law_num}) "
                    f"لسنة {year} ({country}) بين أكثر من مصدر. تم تقديم نص '{best_source}' "
                    f"(مستوى الثقة Tier {best_tier}) وفقاً لقاعدة أولوية الجريدة الرسمية."
                )
    return None


def verify_citation_exists(
    db: Session,
    *,
    country: str,
    official_number: str,
    article_number: str,
    year: int | None = None,
) -> bool:
    """التحقق من أن المادة القانونية المستشهد بها موجودة فعلياً في قاعدة البيانات وليست من مصدر غير رسمي (Tier 5)."""
    clean_law = normalize_digits(official_number.strip())
    clean_art = normalize_digits(article_number.strip())

    stmt = (
        select(LegalArticle.id)
        .join(LegalDocument, LegalArticle.document_id == LegalDocument.id)
        .where(
            LegalDocument.country == country.upper(),
            LegalDocument.official_number == clean_law,
            LegalArticle.article_number == clean_art,
            LegalDocument.source_tier < 5,
        )
    )
    if year is not None:
        stmt = stmt.where(LegalDocument.year == year)

    return db.scalars(stmt).first() is not None

