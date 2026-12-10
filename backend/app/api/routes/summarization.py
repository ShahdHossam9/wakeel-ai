"""مسارات تلخيص القضايا والأحكام القضائية (Case Summarization API - Feature 4)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.agent.tools.case_summarizer import SummaryLevel, summarize_legal_case
from backend.app.api.deps import get_db
from backend.app.schemas.legal_schema import CitationInfo

router = APIRouter(prefix="/summarization", tags=["تلخيص القضايا والأحكام (Case Summarization)"])


class CaseSummarizationRequest(BaseModel):
    """طلب تلخيص حكم قضائي أو ملف قضية."""

    case_text: str = Field(..., min_length=20, description="نص الحكم القضائي أو وقائع القضية")
    summary_level: SummaryLevel = Field(
        default="detailed", description="مستوى التلخيص: one_line | paragraph | detailed"
    )
    country: str = Field(default="EG", description="الدولة: EG | SA | AE")


class CaseSummarizationResponse(BaseModel):
    """استجابة تلخيص الحكم القضائي مع المبدأ القانوني والاستراتيجية المقترحة."""

    summary_level: str
    summary_text: str
    facts: list[str]
    defenses: list[str]
    reasoning: list[str]
    ruling: str
    extracted_legal_principle: str
    suggested_strategy: str
    supporting_citations: list[CitationInfo]
    chunks_processed: int
    disclaimer: str


@router.post(
    "",
    response_model=CaseSummarizationResponse,
    summary="تلخيص حكم قضائي أو ملف قضية (الوقائع، الدفوع، الأسباب، المنطوق، والمبدأ القانوني)",
)
def summarize_case_endpoint(
    payload: CaseSummarizationRequest,
    db: Session = Depends(get_db),
) -> CaseSummarizationResponse:
    """تنفيذ أداة تلخيص القضايا والأحكام واقتراح استراتيجية أولية من محرك CRAG."""
    try:
        res = summarize_legal_case(
            db=db,
            case_text=payload.case_text,
            summary_level=payload.summary_level,
            country=payload.country,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return CaseSummarizationResponse(
        summary_level=res.summary_level,
        summary_text=res.summary_text,
        facts=res.facts,
        defenses=res.defenses,
        reasoning=res.reasoning,
        ruling=res.ruling,
        extracted_legal_principle=res.extracted_legal_principle,
        suggested_strategy=res.suggested_strategy,
        supporting_citations=res.supporting_citations,
        chunks_processed=res.chunks_processed,
        disclaimer=res.disclaimer,
    )

