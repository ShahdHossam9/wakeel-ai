"""مسارات تحليل العقود والمستندات القانونية واستخراج المخاطر (Document Analysis API - Feature 3)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.agent.tools.document_analyzer import analyze_legal_document
from backend.app.api.deps import get_db
from backend.app.schemas.legal_schema import CitationInfo

router = APIRouter(prefix="/analysis", tags=["تحليل المستندات والعقود (Document Analysis)"])


class DocumentAnalysisRequest(BaseModel):
    """طلب تحليل عقد أو مستند قانوني."""

    document_text: str = Field(..., min_length=15, description="نص العقد أو المستند القانوني")
    country: str = Field(default="EG", description="الدولة: EG | SA | AE")


class ExtractedClauseSchema(BaseModel):
    """بند مستخرج مربوط بمكانه الأصلي في المستند."""

    category: str
    location_ref: str
    text: str


class DetectedRiskSchema(BaseModel):
    """مخاطرة قانونية مكتشفة في العقد مربوطة برقم البند/الصفحة والسند القانوني."""

    severity: str
    title: str
    location_ref: str
    clause_excerpt: str
    risk_explanation: str
    recommendation: str
    governing_citation: CitationInfo | None = None


class DocumentAnalysisResponse(BaseModel):
    """التقرير النهائي لتحليل العقد أو المستند القانوني."""

    ocr_confidence: float
    is_low_ocr_confidence: bool
    ocr_warning: str | None
    total_pages: int
    executive_summary: str
    parties: list[str]
    dates: list[str]
    obligations: list[ExtractedClauseSchema]
    penalty_clauses: list[ExtractedClauseSchema]
    termination_clauses: list[ExtractedClauseSchema]
    risks: list[DetectedRiskSchema]
    disclaimer: str


@router.post(
    "",
    response_model=DocumentAnalysisResponse,
    summary="تحليل عقد أو مستند قانوني واستخراج الالتزامات والمخاطر وربطها برقم البند/الصفحة",
)
def analyze_document_endpoint(
    payload: DocumentAnalysisRequest,
    db: Session = Depends(get_db),
) -> DocumentAnalysisResponse:
    """تنفيذ أداة تحليل المستندات وفحص جودة الـ OCR وربط المخاطر بالسند القانوني من CRAG."""
    try:
        res = analyze_legal_document(
            db=db,
            document_text=payload.document_text,
            country=payload.country,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return DocumentAnalysisResponse(
        ocr_confidence=res.ocr_confidence,
        is_low_ocr_confidence=res.is_low_ocr_confidence,
        ocr_warning=res.ocr_warning,
        total_pages=res.total_pages,
        executive_summary=res.executive_summary,
        parties=res.parties,
        dates=res.dates,
        obligations=[
            ExtractedClauseSchema(
                category=o.category, location_ref=o.location_ref, text=o.text
            )
            for o in res.obligations
        ],
        penalty_clauses=[
            ExtractedClauseSchema(
                category=p.category, location_ref=p.location_ref, text=p.text
            )
            for p in res.penalty_clauses
        ],
        termination_clauses=[
            ExtractedClauseSchema(
                category=t.category, location_ref=t.location_ref, text=t.text
            )
            for t in res.termination_clauses
        ],
        risks=[
            DetectedRiskSchema(
                severity=r.severity,
                title=r.title,
                location_ref=r.location_ref,
                clause_excerpt=r.clause_excerpt,
                risk_explanation=r.risk_explanation,
                recommendation=r.recommendation,
                governing_citation=r.governing_citation,
            )
            for r in res.risks
        ],
        disclaimer=res.disclaimer,
    )

