"""محرك الاسترجاع التصحيحي القانوني (Corrective RAG - CRAG Engine).

ينفذ دورة CRAG الكاملة المخصصة للمجال القانوني العربي:
1. Query Rewriting: تحويل السؤال العامي إلى صياغة قانونية فصحى دقيقة (technical.md 2.2).
2. Initial Hybrid Retrieval: استرجاع المواد المرشحة مع الإحالات المرتبطة بها.
3. Retrieval Evaluator: تقييم النتائج وتصنيف الحالة إلى:
   - CORRECT: تنقيح المعرفة (Decompose-then-Recompose Knowledge Refinement) لاستخلاص الفقرات الحاسمة.
   - AMBIGUOUS: تشغيل حلقة استرجاع تصحيحية (Corrective Re-Retrieval) بتفكيك السؤال وتوسيع البحث للمبادئ والأحكام ثم دمج وتنقيح النتائج.
   - INCORRECT: محاولة استرجاع تصحيحية موسّعة، وإذا ظلت غير كافية يتم رفض التخمين رسمياً (Safe Legal Abstention - No Hallucination).
"""

from dataclasses import dataclass, field
from datetime import date
import re
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.rag.reranker import (
    CRAGEvaluationReport,
    CRAGState,
    ChunkGrade,
    evaluate_and_rerank_candidates,
)
from backend.app.rag.retriever import retrieve_hybrid_candidates
from backend.app.schemas.legal_schema import LegalSearchResultItem
from backend.app.utils.arabic import normalize_arabic_text


# قاموس تحويل العبارات العامية الشائعة إلى مصطلحات قانونية فصحى (Query Rewriting - technical.md 2.2)
_COLLOQUIAL_TO_LEGAL_MAP: list[tuple[list[str], str]] = [
    (
        ["مشاني", "طردني", "فصلني", "رفدني", "قطع عيشي", "فنشني", "من غير ما يبلغني"],
        "إنهاء عقد العمل مدة الإنذار القانونية الفصل التعسفي إخطار كتابي",
    ),
    (
        ["مرديش ينفذ", "موفاش", "منفذش", "أخل بالعقد", "تراجع في كلامه", "عايز أفسخ", "الغي العقد"],
        "فسخ العقد للإخلال بالالتزام العقود الملزمة للجانبين إعذار المدين والتعويض العقد شريعة المتعاقدين",
    ),
    (
        ["غرامة كبيرة", "شرط جزائي مبالغ", "مبالغ فيه", "تعويض مبالغ فيه", "شرط جزائي ظالم", "يخفض التعويض"],
        "تخفيض الشرط الجزائي التعويض الاتفاقي المبالغ فيه سلطة القاضي وانعدام الضرر المادة 224",
    ),
    (
        ["حصلت كارثة", "ظروف قهرية", "تعويم", "غلاء الأسعار", "مش قادر أنفذ العقد", "خسارة كبيرة"],
        "نظرية الظروف الطارئة حوادث استثنائية عامة التزام مرهق رد الالتزام إلى الحد المعقول المادة 147",
    ),
    (
        ["بوظلي", "خبطلي", "تسبب في ضرر", "أذاني", "عايز تعويض عن الضرر"],
        "المسؤولية التقصيرية العمل غير المشروع كل خطأ سبب ضرراً للغير يلزم من ارتكبه بالتعويض المادة 163",
    ),
]


@dataclass
class RefinedLegalStrip:
    """مقطع معرفي قانوني منقّح (Decompose-then-Recompose) مربوط بمصدره الموثق."""

    refined_clauses: list[str]
    full_article_text: str
    legal_principle: str | None
    item: LegalSearchResultItem
    grade: str


@dataclass
class CRAGPipelineResult:
    """النتيجة النهائية لدورة Corrective RAG القانونية."""

    original_query: str
    rewritten_query: str
    initial_state: CRAGState
    final_state: CRAGState
    confidence: float
    corrective_action_taken: str
    can_answer: bool
    abstention_reason: str | None
    refined_knowledge: list[RefinedLegalStrip] = field(default_factory=list)
    results: list[LegalSearchResultItem] = field(default_factory=list)
    disclaimer: str = settings.legal_disclaimer


def rewrite_colloquial_to_legal(query: str) -> str:
    """إعادة صياغة الاستفسار العامي إلى مصطلحات قانونية عربية فصحى لتعزيز الاسترجاع."""
    norm_q = normalize_arabic_text(query)
    expansions: list[str] = [query.strip()]

    for triggers, legal_expansion in _COLLOQUIAL_TO_LEGAL_MAP:
        for trig in triggers:
            if normalize_arabic_text(trig) in norm_q:
                expansions.append(legal_expansion)
                break

    return " | ".join(dict.fromkeys(expansions))


def refine_article_knowledge(
    query: str,
    rewritten_query: str,
    item: LegalSearchResultItem,
) -> list[str]:
    """تنقيح المعرفة (Decompose-then-Recompose): تقسيم المادة إلى فقرات واستخلاص الفقرات الأدق ارتباطاً بالسؤال."""
    raw_clauses = [
        c.strip()
        for c in re.split(r"\n+|(?<=\.)\s+", item.article_text)
        if c.strip()
    ]
    if len(raw_clauses) <= 1:
        return [item.article_text.strip()]

    combined_q = normalize_arabic_text(f"{query} {rewritten_query}")
    q_tokens = [t for t in combined_q.split() if len(t) >= 3]

    scored_clauses: list[tuple[float, int, str]] = []
    for idx, clause in enumerate(raw_clauses):
        norm_clause = normalize_arabic_text(clause)
        hits = sum(1.0 for t in q_tokens if t in norm_clause)
        hits += sum(
            0.5 for t in q_tokens if t not in norm_clause and len(t) >= 4 and t[:4] in norm_clause
        )
        scored_clauses.append((hits, idx, clause))

    # الاحتفاظ بالفقرات المرتبطة بترتيبها الأصلي، أو المادة كاملة إذا كانت جميع الفقرات متكافئة
    selected = [clause for hits, _, clause in scored_clauses if hits > 0]
    if not selected:
        return [item.article_text.strip()]
    return selected


def run_corrective_rag(
    db: Session,
    query: str,
    *,
    country: str | None = None,
    law_category: str | None = None,
    doc_type: str | None = None,
    as_of_date: date | None = None,
    top_k: int = 5,
) -> CRAGPipelineResult:
    """تشغيل دورة الاسترجاع التصحيحي (Corrective RAG - CRAG) الكاملة."""
    # 1. إعادة صياغة السؤال القانوني (Colloquial -> Formal Legal Query)
    rewritten_query = rewrite_colloquial_to_legal(query)

    # 2. الاسترجاع الهجين الأولي
    initial_candidates = retrieve_hybrid_candidates(
        db=db,
        query=rewritten_query,
        country=country,
        law_category=law_category,
        doc_type=doc_type,
        as_of_date=as_of_date,
        top_k=max(top_k, 6),
    )

    # 3. تقييم الاسترجاع الأولي بواسطة CRAG Evaluator
    eval_report: CRAGEvaluationReport = evaluate_and_rerank_candidates(
        query=query,
        rewritten_query=rewritten_query,
        candidates=initial_candidates,
    )
    initial_state = eval_report.state
    final_state = initial_state
    corrective_action = "none_needed_direct_refinement"

    # 4. المسار التصحيحي في حال كانت النتيجة AMBIGUOUS أو INCORRECT
    if initial_state in (CRAGState.AMBIGUOUS, CRAGState.INCORRECT):
        corrective_action = "corrective_query_decomposition_and_broadened_retrieval"
        corrective_queries = _generate_corrective_subqueries(query, rewritten_query)

        merged_by_article_id: dict[int, LegalSearchResultItem] = {
            c.citation.article_id: c for c in initial_candidates
        }

        for sub_q in corrective_queries:
            # في المسار التصحيحي نوسّع البحث ليشمل جميع أنواع الوثائق الرسمية (قوانين + مبادئ قضائية) بدون قيد تصنيف ضيق
            sub_candidates = retrieve_hybrid_candidates(
                db=db,
                query=sub_q,
                country=country,
                law_category=None,
                doc_type=None,
                as_of_date=as_of_date,
                top_k=max(top_k, 6),
            )
            for sc in sub_candidates:
                art_id = sc.citation.article_id
                if art_id not in merged_by_article_id or sc.score > merged_by_article_id[art_id].score:
                    merged_by_article_id[art_id] = sc

        eval_report = evaluate_and_rerank_candidates(
            query=query,
            rewritten_query=" ".join(corrective_queries),
            candidates=list(merged_by_article_id.values()),
        )
        final_state = eval_report.state

    # 5. فلترة المواد غير المرتبطة (IRRELEVANT) وتنقيح المعرفة (Knowledge Refinement)
    usable_candidates = [
        ev
        for ev in eval_report.evaluated_items
        if ev.grade in (ChunkGrade.RELEVANT, ChunkGrade.PARTIAL)
    ][:top_k]

    if final_state == CRAGState.INCORRECT or not usable_candidates:
        return CRAGPipelineResult(
            original_query=query,
            rewritten_query=rewritten_query,
            initial_state=initial_state,
            final_state=CRAGState.INCORRECT,
            confidence=eval_report.confidence,
            corrective_action_taken="corrective_retry_exhausted_safe_abstention",
            can_answer=False,
            abstention_reason=(
                "لا يوجد مصدر تشريعي أو قضائي كافٍ وموثق في قاعدة المعرفة الحالية للإجابة على هذا السؤال بدقة. "
                "يمتنع النظام عن الإجابة تطبيقاَ لمبدأ منع اختلاق النصوص القانونية (No Hallucination)."
            ),
            refined_knowledge=[],
            results=[],
        )

    refined_strips: list[RefinedLegalStrip] = []
    final_items: list[LegalSearchResultItem] = []

    for ev in usable_candidates:
        clauses = refine_article_knowledge(query, rewritten_query, ev.item)
        refined_strips.append(
            RefinedLegalStrip(
                refined_clauses=clauses,
                full_article_text=ev.item.article_text,
                legal_principle=ev.item.legal_principle,
                item=ev.item,
                grade=ev.grade.value,
            )
        )
        final_items.append(ev.item)

    return CRAGPipelineResult(
        original_query=query,
        rewritten_query=rewritten_query,
        initial_state=initial_state,
        final_state=final_state,
        confidence=eval_report.confidence,
        corrective_action_taken=corrective_action,
        can_answer=True,
        abstention_reason=None,
        refined_knowledge=refined_strips,
        results=final_items,
    )


def _generate_corrective_subqueries(query: str, rewritten_query: str) -> list[str]:
    """توليد استعلامات فرعية تصحيحية عند غموض أو ضعف الاسترجاع الأولي."""
    norm = normalize_arabic_text(query)
    subqueries: list[str] = [rewritten_query]

    # تقسيم السؤال الطويل على أدوات العطف والفواصل لتفكيك الوقائع المركبة
    parts = [p.strip() for p in re.split(r"[،,؟?]|(?:\s+و\s+)|(?:\s+أو\s+)", query) if len(p.strip()) >= 5]
    for p in parts:
        subqueries.append(rewrite_colloquial_to_legal(p))

    # إضافة مفاهيم قانونية عامة مرتبطة بالكلمات الجذرية في السؤال
    if any(w in norm for w in ["عقد", "اتفاق", "التزام", "شرط"]):
        subqueries.append("العقد شريعة المتعاقدين تنفيذ العقد بحسن نية فسخ العقد الشرط الجزائي")
    if any(w in norm for w in ["عمل", "موظف", "عامل", "راتب", "انذار"]):
        subqueries.append("إنهاء عقد العمل مدة الإنذار القانونية")

    return list(dict.fromkeys(subqueries))
