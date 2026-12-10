"""مقيّم الاسترجاع وإعادة الترتيب لنظام CRAG القانوني (CRAG Retrieval Evaluator & Reranker).

يقوم هذا المكوّن بدور الـ Retrieval Evaluator في معمارية Corrective RAG (CRAG):
1. يعيد تقييم كل مادة مسترجعة بدقة (Reranking) بناءً على تغطية المصطلحات القانونية، ومستوى ثقة المصدر (Source Tier).
2. يصنّف كل مادة إلى: RELEVANT (مرتبطة مباشرة)، AMBIGUOUS (مرتبطة جزئياً)، أو IRRELEVANT (غير مرتبطة).
3. يحدد القرار التصحيحي الشامل للـ CRAG:
   - CORRECT: المواد المسترجعة كافية وموثوقة -> الانتقال إلى تنقيح المعرفة (Knowledge Refinement).
   - AMBIGUOUS: المواد تغطي جزءاً فقط من المسألة -> تشغيل حلقة تصحيح وتوسيع الاستعلام (Corrective Query Expansion).
   - INCORRECT: المواد غير مرتبطة بالسؤال -> إعادة صياغة وتفكيك الاستعلام، وإذا استمر الفشل يمتنع الـ Agent عن التخمين (Safe Legal Abstention).
"""

from dataclasses import dataclass
from enum import Enum
from backend.app.rag.retriever import _ARABIC_STOPWORDS
from backend.app.schemas.legal_schema import LegalSearchResultItem
from backend.app.utils.arabic import normalize_arabic_text


class CRAGState(str, Enum):
    """حالات تقييم الاسترجاع الثلاث في نظام Corrective RAG."""

    CORRECT = "correct"
    AMBIGUOUS = "ambiguous"
    INCORRECT = "incorrect"


class ChunkGrade(str, Enum):
    """تصنيف مدى ارتباط المادة الواحدة بالسؤال القانوني."""

    RELEVANT = "relevant"
    PARTIAL = "partial"
    IRRELEVANT = "irrelevant"


@dataclass
class EvaluatedCandidate:
    """مادة قانونية بعد تقييمها وإعادة ترتيبها بواسطة CRAG Evaluator."""

    item: LegalSearchResultItem
    rerank_score: float
    grade: ChunkGrade
    rationale: str


@dataclass
class CRAGEvaluationReport:
    """تقرير تقييم CRAG الشامل لمجموعة النتائج المسترجعة."""

    state: CRAGState
    confidence: float
    evaluated_items: list[EvaluatedCandidate]


# عتبات الثقة المعتمدة في CRAG القانوني
CORRECT_THRESHOLD = 0.58
AMBIGUOUS_THRESHOLD = 0.32


def evaluate_and_rerank_candidates(
    query: str,
    rewritten_query: str,
    candidates: list[LegalSearchResultItem],
) -> CRAGEvaluationReport:
    """تقييم المواد المسترجعة وإعادة ترتيبها وتحديد حالة CRAG (CORRECT | AMBIGUOUS | INCORRECT)."""
    if not candidates:
        return CRAGEvaluationReport(
            state=CRAGState.INCORRECT,
            confidence=0.0,
            evaluated_items=[],
        )

    combined_q = normalize_arabic_text(f"{query} {rewritten_query}")
    q_tokens = [
        tok
        for tok in dict.fromkeys(combined_q.split())
        if len(tok) >= 3 and tok not in _ARABIC_STOPWORDS
    ]

    evaluated: list[EvaluatedCandidate] = []
    for item in candidates:
        doc_norm = normalize_arabic_text(
            f"{item.article_text} {item.legal_principle or ''} {item.citation.law_title}"
        )

        # حساب التغطية الدقيقة للمصطلحات القانونية في المادة
        exact_hits = sum(1 for tok in q_tokens if tok in doc_norm)
        stem_hits = sum(
            0.6 for tok in q_tokens if tok not in doc_norm and len(tok) >= 4 and tok[:4] in doc_norm
        )
        coverage = min(1.0, (exact_hits + stem_hits) / max(1, min(len(q_tokens), 6)))

        # مكافأة المصادر السيادية (Tier 1: الجريدة الرسمية، Tier 2: بوابات التشريعات الحكومية)
        authority_weight = 1.0 if item.citation.source_tier in (1, 2) else 0.92
        rerank_score = round(min(1.0, (0.5 * item.score + 0.5 * coverage) * authority_weight), 4)

        if rerank_score >= CORRECT_THRESHOLD:
            grade = ChunkGrade.RELEVANT
            rationale = f"تطابق قانوني مباشر وموثق (Tier {item.citation.source_tier})"
        elif rerank_score >= AMBIGUOUS_THRESHOLD:
            grade = ChunkGrade.PARTIAL
            rationale = "تغطية جزئية للمسألة القانونية تحتاج تعزيزاً أو تفصيلاً"
        else:
            grade = ChunkGrade.IRRELEVANT
            rationale = "ارتباط ضعيف بالسؤال القانوني المطروح"

        item.score = rerank_score
        evaluated.append(
            EvaluatedCandidate(
                item=item,
                rerank_score=rerank_score,
                grade=grade,
                rationale=rationale,
            )
        )

    evaluated.sort(key=lambda e: (-e.rerank_score, e.item.citation.source_tier))
    best_score = evaluated[0].rerank_score if evaluated else 0.0

    has_relevant = any(e.grade == ChunkGrade.RELEVANT for e in evaluated)
    has_partial = any(e.grade == ChunkGrade.PARTIAL for e in evaluated)

    if has_relevant:
        state = CRAGState.CORRECT
    elif has_partial:
        state = CRAGState.AMBIGUOUS
    else:
        state = CRAGState.INCORRECT

    return CRAGEvaluationReport(
        state=state,
        confidence=best_score,
        evaluated_items=evaluated,
    )

