"""أداة البحث القانوني الذكي للـ Agent باستخدام محرك Corrective RAG (CRAG)."""

from dataclasses import dataclass
from datetime import date
from sqlalchemy.orm import Session

from backend.app.rag.crag import CRAGPipelineResult, run_corrective_rag


@dataclass
class LegalSearchToolOutput:
    """مخرجات أداة البحث القانوني الموجهة للـ Agent Orchestrator."""

    crag_result: CRAGPipelineResult
    formatted_context_xml: str


def execute_legal_search_tool(
    db: Session,
    query: str,
    *,
    country: str | None = None,
    law_category: str | None = None,
    doc_type: str | None = None,
    as_of_date: date | None = None,
    top_k: int = 5,
) -> LegalSearchToolOutput:
    """تنفيذ أداة البحث القانوني عبر محرك CRAG وتجهيز السياق الموثق للـ LLM."""
    crag_res = run_corrective_rag(
        db=db,
        query=query,
        country=country,
        law_category=law_category,
        doc_type=doc_type,
        as_of_date=as_of_date,
        top_k=top_k,
    )
    xml_context = format_retrieved_sources_for_prompt(crag_res)
    return LegalSearchToolOutput(
        crag_result=crag_res,
        formatted_context_xml=xml_context,
    )


def format_retrieved_sources_for_prompt(crag_res: CRAGPipelineResult) -> str:
    """تنسيق النصوص القانونية المنقّحة ومصادرها داخل وسم <retrieved_legal_sources> لمنع الهلوسة."""
    if not crag_res.can_answer or not crag_res.refined_knowledge:
        return "<retrieved_legal_sources>\nNO_SUFFICIENT_OFFICIAL_SOURCES\n</retrieved_legal_sources>"

    blocks: list[str] = ["<retrieved_legal_sources>"]
    for idx, strip in enumerate(crag_res.refined_knowledge, start=1):
        cit = strip.item.citation
        refined_text = "\n".join(f"  - {c}" for c in strip.refined_clauses)
        linked_str = ""
        if strip.item.linked_articles:
            linked_parts = [
                f"المادة ({la.article_number}): {la.original_text or 'نص مرجعي'}"
                for la in strip.item.linked_articles
            ]
            linked_str = "\n  المواد المحال إليها المرتبطة:\n    " + "\n    ".join(linked_parts)

        block = (
            f'  <source index="{idx}" country="{cit.country}" tier="{cit.source_tier}" '
            f'doc_type="{cit.doc_type}" law_number="{cit.official_number}" year="{cit.year}" '
            f'article="{cit.article_number}">\n'
            f"    التشريع/المرجع: {cit.law_title} رقم ({cit.official_number}) لسنة {cit.year}\n"
            f"    المصدر الرسمي: {cit.source_name} (Tier {cit.source_tier})"
            f"{f' - {cit.gazette_ref}' if cit.gazette_ref else ''}\n"
            f"    رقم المادة: المادة ({cit.article_number}) [النسخة {cit.version_number}]\n"
            f"    المبدأ القانوني: {strip.legal_principle or 'غير محدد'}\n"
            f"    الفقرات الحاسمة المنقّحة (CRAG Refined):\n{refined_text}\n"
            f"    النص الكامل للمادة:\n    {strip.full_article_text}"
            f"{linked_str}\n"
            f"  </source>"
        )
        blocks.append(block)

    blocks.append("</retrieved_legal_sources>")
    return "\n".join(blocks)

