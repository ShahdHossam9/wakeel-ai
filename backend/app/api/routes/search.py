"""مسارات البحث القانوني الذكي والـ Agent Orchestrator باستخدام معمارية Corrective RAG (CRAG)."""

from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.agent.orchestrator import AgentOrchestrator
from backend.app.api.deps import get_db
from backend.app.rag.crag import run_corrective_rag
from backend.app.schemas.legal_schema import (
    AgentQueryRequest,
    AgentQueryResponse,
    AgentStepTraceSchema,
    LegalSearchResponse,
)
from backend.app.utils.arabic import normalize_arabic_text

router = APIRouter(prefix="/search", tags=["البحث القانوني الذكي والـ Agent (CRAG Legal Search)"])


@router.get(
    "",
    response_model=LegalSearchResponse,
    summary="بحث قانوني تصحيحي (Corrective RAG - CRAG) مع تقييم الثقة وتنقيح المعرفة وتوثيق المصادر",
)
def search_laws(
    q: str = Query(..., min_length=2, description="سؤال أو وصف واقعة قانونية بالعربية (فصحى أو عامية)"),
    country: str | None = Query(default=None, description="الدولة: EG | SA | AE"),
    law_category: str | None = Query(default=None, description="التصنيف: مدني، تجاري، عمالي..."),
    doc_type: str | None = Query(default=None, description="نوع المصدر: law | judgment | principle..."),
    as_of_date: date | None = Query(
        default=None, description="تاريخ الواقعة للبحث في النسخة السارية وقتها"
    ),
    top_k: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
) -> LegalSearchResponse:
    """تنفيذ دورة Corrective RAG (إعادة صياغة العامية -> استرجاع هجين -> تقييم CRAG -> تصحيح وتنقيح المعرفة)."""
    crag_res = run_corrective_rag(
        db=db,
        query=q,
        country=country,
        law_category=law_category,
        doc_type=doc_type,
        as_of_date=as_of_date,
        top_k=top_k,
    )

    enriched_items = []
    for strip in crag_res.refined_knowledge:
        item = strip.item
        item.refined_clauses = strip.refined_clauses
        item.relevance_grade = strip.grade
        enriched_items.append(item)

    return LegalSearchResponse(
        query=q,
        rewritten_query=crag_res.rewritten_query,
        normalized_query=normalize_arabic_text(q),
        crag_initial_state=crag_res.initial_state.value,
        crag_final_state=crag_res.final_state.value,
        corrective_action_taken=crag_res.corrective_action_taken,
        confidence=crag_res.confidence,
        total_results=len(enriched_items),
        has_sufficient_sources=crag_res.can_answer,
        abstention_reason=crag_res.abstention_reason,
        conflict_warning=None,
        disclaimer=crag_res.disclaimer,
        results=enriched_items,
    )


@router.post(
    "/ask",
    response_model=AgentQueryResponse,
    summary="سؤال الوكيل القانوني الذكي (Agent Orchestrator + CRAG + Guardrails)",
)
def ask_legal_agent(
    payload: AgentQueryRequest,
    db: Session = Depends(get_db),
) -> AgentQueryResponse:
    """تشغيل الـ Agent Orchestrator للإجابة القانونية الموثقة مع فحص الـ Citations والـ Guardrails."""
    orchestrator = AgentOrchestrator()
    res = orchestrator.run_legal_query(
        db=db,
        query=payload.query,
        country=payload.country,
        law_category=payload.law_category,
        doc_type=payload.doc_type,
        as_of_date=payload.as_of_date,
        top_k=payload.top_k,
    )
    ver = res.citation_verification
    return AgentQueryResponse(
        query=res.query,
        sanitized_query=res.sanitized_query,
        selected_tool=res.selected_tool,
        can_answer=res.can_answer,
        answer=res.answer,
        crag_initial_state=res.crag_initial_state,
        crag_final_state=res.crag_final_state,
        corrective_action_taken=res.corrective_action_taken,
        confidence=res.confidence,
        citations_verified=ver.is_valid if ver is not None else False,
        verified_articles=ver.verified_articles if ver is not None else [],
        hallucinated_articles=ver.hallucinated_articles if ver is not None else [],
        prompt_injection_detected=res.prompt_injection_detected,
        citations=res.citations,
        results=res.results,
        trace_steps=[
            AgentStepTraceSchema(
                step_number=s.step_number,
                action=s.action,
                detail=s.detail,
                status=s.status,
            )
            for s in res.trace_steps
        ],
        model_used=res.model_used,
        disclaimer=res.disclaimer,
    )
