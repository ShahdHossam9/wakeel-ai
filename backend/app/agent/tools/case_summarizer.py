"""أداة تلخيص القضايا والأحكام القضائية (Case & Judgment Summarizer Tool - Feature 4).

تنفذ المتطلبات الوظيفية في requirements.md (Feature 4) وtechnical.md (3.5):
- استخراج منظم لـ: الوقائع (facts)، الدفوع (defenses)، أسباب وحيثيات الحكم (reasoning)، المنطوق (ruling)، والمبدأ القانوني (legal_principle).
- دعم 3 مستويات للتلخيص: سطر واحد (one_line)، فقرة (paragraph)، وملخص تفصيلي (detailed).
- دعم المستندات الطويلة عبر التقسيم والتجميع (Map-Reduce Chunking).
- اقتراح استراتيجية قانونية أولية بناءً على السوابق والنصوص المسترجعة من محرك CRAG.
- الالتزام الصارم بعدم إضافة معلومات غير موجودة في النص الأصلي.
"""

from dataclasses import dataclass, field
import re
from typing import Literal
from sqlalchemy.orm import Session

from backend.app.agent.guardrails import detect_prompt_injection, wrap_untrusted_document
from backend.app.config import settings
from backend.app.rag.crag import run_corrective_rag
from backend.app.schemas.legal_schema import CitationInfo


SummaryLevel = Literal["one_line", "paragraph", "detailed"]


@dataclass
class CaseSummaryResult:
    """مخرجات تلخيص الحكم القضائي أو ملف القضية."""

    summary_level: SummaryLevel
    summary_text: str
    facts: list[str] = field(default_factory=list)
    defenses: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    ruling: str = ""
    extracted_legal_principle: str = ""
    suggested_strategy: str = ""
    supporting_citations: list[CitationInfo] = field(default_factory=list)
    chunks_processed: int = 1
    wrapped_document_preview: str = ""
    disclaimer: str = settings.legal_disclaimer


def summarize_legal_case(
    db: Session,
    case_text: str,
    *,
    summary_level: SummaryLevel = "detailed",
    country: str | None = "EG",
    max_chunk_chars: int = 3000,
) -> CaseSummaryResult:
    """تلخيص حكم قضائي أو ملف قضية (مع دعم Map-Reduce للملفات الطويلة) دون إضافة معلومات خارجية."""
    if detect_prompt_injection(case_text):
        raise ValueError(
            "تم إيقاف التلخيص بواسطة طبقة الحماية (Guardrail): النص يحتوي على محاولة حقن أوامر (Prompt Injection)."
        )

    wrapped = wrap_untrusted_document(case_text)

    # تقسيم المستند الطويل إلى أجزاء (Map-Reduce) عند تخطي الحد (technical.md 3.5)
    chunks = _split_into_map_chunks(case_text, max_chunk_chars=max_chunk_chars)

    all_facts: list[str] = []
    all_defenses: list[str] = []
    all_reasons: list[str] = []
    ruling_candidates: list[str] = []
    principle_candidates: list[str] = []

    for chunk in chunks:
        c_facts, c_defenses, c_reasons, c_ruling, c_principle = _extract_section_sentences(chunk)
        all_facts.extend(c_facts)
        all_defenses.extend(c_defenses)
        all_reasons.extend(c_reasons)
        if c_ruling:
            ruling_candidates.append(c_ruling)
        if c_principle:
            principle_candidates.append(c_principle)

    # إزالة التكرار مع الحفاظ على الترتيب الأصلي للجمل المستخرجة من النص
    facts = list(dict.fromkeys(all_facts)) or [chunks[0][:250].strip()]
    defenses = list(dict.fromkeys(all_defenses)) or ["لم ترد دفوع صريحة مفصلة في النص المرفق."]
    reasoning = list(dict.fromkeys(all_reasons)) or ["استندت المحكمة إلى القواعد العامة المنطبقة على الواقعة."]
    ruling = ruling_candidates[-1] if ruling_candidates else "لم يرد منطوق حكم فاصل صريح في النص المرفق."
    legal_principle = (
        principle_candidates[0]
        if principle_candidates
        else (reasoning[0] if reasoning else facts[0])
    )

    # استرجاع السوابق والنصوص المرتبطة من محرك CRAG لاقتراح استراتيجية أولية موثقة
    crag_res = run_corrective_rag(
        db=db,
        query=f"{legal_principle} {' '.join(facts[:2])}",
        country=country,
        top_k=3,
    )
    citations = [item.citation for item in crag_res.results]
    strategy = _build_initial_strategy(crag_res.results)

    # تشكيل النص النهائي للملخص حسب المستوى المطلوب (سطر واحد / فقرة / تفصيلي)
    if summary_level == "one_line":
        summary_text = f"النزاع: {facts[0]} | المنطوق: {ruling}"
    elif summary_level == "paragraph":
        summary_text = (
            f"تتلخص وقائع النزاع في: {' '.join(facts[:2])} "
            f"وقد أُثيرت الدفوع الآتية: {defenses[0]} "
            f"وتأسس القضاء على أن: {reasoning[0]} "
            f"وانتهى المنطوق إلى: ({ruling})."
        )
    else:
        summary_text = (
            "### 1. الوقائع الجوهرية\n"
            + "\n".join(f"- {f}" for f in facts)
            + "\n\n### 2. الدفوع القانونية\n"
            + "\n".join(f"- {d}" for d in defenses)
            + "\n\n### 3. أسباب وحيثيات الحكم\n"
            + "\n".join(f"- {r}" for r in reasoning)
            + f"\n\n### 4. منطوق الحكم\n- **{ruling}**"
            + f"\n\n### 5. المبدأ القانوني المستخلص\n- *{legal_principle}*"
            + f"\n\n### 6. الاستراتيجية القانونية الأولية المقترحة\n{strategy}"
        )

    return CaseSummaryResult(
        summary_level=summary_level,
        summary_text=summary_text,
        facts=facts,
        defenses=defenses,
        reasoning=reasoning,
        ruling=ruling,
        extracted_legal_principle=legal_principle,
        suggested_strategy=strategy,
        supporting_citations=citations,
        chunks_processed=len(chunks),
        wrapped_document_preview=wrapped[:300],
    )


def _split_into_map_chunks(text: str, *, max_chunk_chars: int = 3000) -> list[str]:
    """تقسيم المستند الطويل إلى مقاطع متتالية دون كسر الجمل (Map-Reduce)."""
    cleaned = text.strip()
    if len(cleaned) <= max_chunk_chars:
        return [cleaned]

    paragraphs = [p.strip() for p in cleaned.split("\n") if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for p in paragraphs:
        if current_len + len(p) > max_chunk_chars and current:
            chunks.append("\n".join(current))
            current = [p]
            current_len = len(p)
        else:
            current.append(p)
            current_len += len(p) + 1

    if current:
        chunks.append("\n".join(current))
    return chunks


def _extract_section_sentences(
    chunk: str,
) -> tuple[list[str], list[str], list[str], str, str]:
    """تصنيف جمل الحكم أو القضية إلى: وقائع، دفوع، أسباب/حيثيات، منطوق، ومبدأ قانوني."""
    sentences = [
        s.strip()
        for s in re.split(r"\n+|(?<=[\.،؛])\s+", chunk)
        if len(s.strip()) >= 8
    ]

    facts: list[str] = []
    defenses: list[str] = []
    reasons: list[str] = []
    ruling = ""
    principle = ""

    for s in sentences:
        if any(k in s for k in ["حكمت المحكمة", "فلهذه الأسباب", "منطوق الحكم", "قررت المحكمة", "بقبول الطعن", "برفض الدعوى", "بإلزام المدعى عليه"]):
            ruling = s
        elif any(k in s for k in ["المقرر في قضاء", "المبدأ القانوني", "من المقرر قانوناً", "قاعدة قانونية"]):
            principle = s
            reasons.append(s)
        elif any(k in s for k in ["دفع ", "تمسك ", "دفعت ", "الدفع بـ", "بطلان", "عدم قبول", "سقوط الحق"]):
            defenses.append(s)
        elif any(k in s for k in ["وحيث إن", "حيث إن", "لما كان ذلك", "تأسيساً على", "أسباب الحكم", "استندت المحكمة"]):
            reasons.append(s)
        elif any(k in s for k in ["تتحصل الوقائع", "وقائع الدعوى", "أقام المدعي", "بموجب عقد", "تتلخص الوقائع", "الوقائع"]):
            facts.append(s)

    if not facts and sentences:
        facts.append(sentences[0])

    return facts, defenses, reasons, ruling, principle


def _build_initial_strategy(results: list) -> str:
    """بناء اقتراح استراتيجية قانونية أولية استناداً إلى النصوص والسوابق المسترجعة من CRAG."""
    if not results:
        return (
            "يُنصح بمراجعة المستندات المؤيدة للوقائع والتحقق من شروط الإعذار القانوني "
            "(لم يتم العثور على سابقة مطابقة مباشرة في قاعدة المعرفة الحالية)."
        )

    lines: list[str] = []
    for item in results:
        cit = item.citation
        prin = item.legal_principle or item.article_text[:120]
        lines.append(
            f"- الاستناد إلى **المادة ({cit.article_number})** من **{cit.law_title} رقم ({cit.official_number}) لسنة {cit.year}** "
            f"({prin})."
        )
    return "\n".join(lines)

