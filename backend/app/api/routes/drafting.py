"""مسارات صياغة المستندات القانونية والتصدير بدعم RTL (Document Drafting API - Feature 2)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.agent.tools.document_drafter import (
    ExportFormat,
    TemplateType,
    draft_legal_document,
    load_legal_templates,
)
from backend.app.api.deps import get_db
from backend.app.schemas.legal_schema import CitationInfo

router = APIRouter(prefix="/drafting", tags=["صياغة المستندات القانونية (Document Drafting)"])


class DocumentDraftingRequest(BaseModel):
    """طلب صياغة مسودة مستند قانوني (عقد / إنذار / مذكرة دفاع)."""

    template_type: TemplateType = Field(
        default="contract", description="نوع القالب: contract | legal_notice | defense_memo"
    )
    country: str = Field(default="EG", description="الدولة: EG | SA | AE")
    first_party: str = Field(..., min_length=3, description="بيانات الطرف الأول / المنذر / المدعي")
    second_party: str = Field(..., min_length=3, description="بيانات الطرف الثاني / المنذر إليه / المدعى عليه")
    subject_and_facts: str = Field(..., min_length=10, description="موضوع المستند والوقائع الأساسية")
    requests_or_terms: str = Field(..., min_length=10, description="البنود المطلوبة أو الطلبات الختامية")
    modification_instruction: str | None = Field(
        default=None,
        description="تعديل تفاعلي بالمحادثة (مثال: 'خلي الصياغة أقوى'، 'ضيف بند للتعويض')",
    )
    export_format: ExportFormat = Field(
        default="word_doc_rtl",
        description="صيغة التصدير: word_doc_rtl | printable_html_rtl | markdown",
    )


class DocumentDraftingResponse(BaseModel):
    """استجابة صياغة المسودة القانونية مع التوثيق وملف التصدير الجاهز."""

    template_type: str
    title: str
    country: str
    draft_markdown: str
    exported_content: str
    export_format: str
    export_mime_type: str
    export_filename: str
    citations_verified: bool
    citations: list[CitationInfo]
    disclaimer: str


@router.get("/templates", summary="استعراض القوالب القانونية المتاحة للصياغة")
def get_available_templates() -> dict:
    """إرجاع قائمة القوالب القانونية القياسية المعتمدة في النظام."""
    return load_legal_templates()


@router.post(
    "",
    response_model=DocumentDraftingResponse,
    summary="صياغة مسودة مستند قانوني موثق من قاعدة المعرفة مع التصدير بصيغة Word/PDF RTL",
)
def draft_document_endpoint(
    payload: DocumentDraftingRequest,
    db: Session = Depends(get_db),
) -> DocumentDraftingResponse:
    """توليد مسودة مستند قانوني مبنية على القالب وموثقة من CRAG مع التحقق من الـ Citations."""
    try:
        res = draft_legal_document(
            db=db,
            template_type=payload.template_type,
            country=payload.country,
            first_party=payload.first_party,
            second_party=payload.second_party,
            subject_and_facts=payload.subject_and_facts,
            requests_or_terms=payload.requests_or_terms,
            modification_instruction=payload.modification_instruction,
            export_format=payload.export_format,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return DocumentDraftingResponse(
        template_type=res.template_type,
        title=res.title,
        country=res.country,
        draft_markdown=res.draft_markdown,
        exported_content=res.exported_content,
        export_format=res.export_format,
        export_mime_type=res.export_mime_type,
        export_filename=res.export_filename,
        citations_verified=res.citation_verification.is_valid if res.citation_verification else True,
        citations=res.citations,
        disclaimer=res.disclaimer,
    )

