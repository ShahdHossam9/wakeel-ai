"""مخططات البيانات (Pydantic Schemas) لقاعدة بيانات القوانين والتشريعات والأحكام."""

from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


CountryCode = Literal["EG", "SA", "AE"]
DocType = Literal["law", "decree", "regulation", "judgment", "principle", "fatwa"]
DocumentStatus = Literal["active", "amended", "repealed"]


class LegalArticleCreate(BaseModel):
    """بيانات إدخال مادة قانونية أو فقرة حكم قضائي جديدة أو معدّلة."""

    part_title: str | None = Field(default=None, description="الكتاب أو الباب")
    chapter_title: str | None = Field(default=None, description="الفصل أو الفرع")
    article_number: str = Field(..., description="رقم المادة أو البند (مثال: 147)")
    original_text: str = Field(..., min_length=5, description="النص الرسمي الكامل للمادة")
    legal_principle: str | None = Field(default=None, description="المبدأ القانوني المستخلص")
    effective_from: date | None = Field(default=None, description="تاريخ بداية سريان هذه النسخة")
    effective_to: date | None = Field(default=None, description="تاريخ انتهاء سريان هذه النسخة")
    amendment_note: str | None = Field(
        default=None, description="بيان التعديل (مثال: معدلة بالقانون رقم ... لسنة ...)"
    )
    keywords: list[str] = Field(default_factory=list, description="الكلمات المفتاحية القانونية")


class LegalDocumentCreate(BaseModel):
    """بيانات إنشاء وثيقة تشريعية أو قضائية وفق هيكل الـ Metadata في sources.md."""

    country: CountryCode = Field(default="EG", description="الدولة: EG | SA | AE")
    doc_type: DocType = Field(default="law", description="نوع الوثيقة")
    law_category: str = Field(default="مدني", description="التصنيف الموضوعي للقانون")
    title: str = Field(..., min_length=3, description="اسم القانون أو عنوان المبدأ/الحكم")
    official_number: str = Field(..., description="رقم القانون أو رقم الطعن/الحكم")
    year: int = Field(..., ge=1800, le=2100, description="سنة الإصدار")
    court_name: str | None = Field(default=None, description="اسم المحكمة للأحكام القضائية")
    source_name: str = Field(..., description="اسم المصدر الرسمي")
    source_url: str | None = Field(default=None, description="رابط المصدر المحقق")
    source_tier: int = Field(
        default=1,
        ge=1,
        le=5,
        description="مستوى الثقة (1: الجريدة الرسمية .. 5: غير رسمي للاستكشاف فقط)",
    )
    gazette_ref: str | None = Field(default=None, description="رقم العدد وتاريخه في الجريدة الرسمية")
    effective_from: date | None = Field(default=None, description="تاريخ بداية السريان")
    effective_to: date | None = Field(default=None, description="تاريخ انتهاء السريان")
    status: DocumentStatus = Field(default="active", description="حالة التشريع")
    retrieved_at: date | None = Field(default=None, description="تاريخ التحقق من المصدر")
    license_note: str | None = Field(default=None, description="ملاحظات الترخيص وشروط الاستخدام")
    articles: list[LegalArticleCreate] = Field(
        default_factory=list, description="قائمة المواد القانونية التابعة للوثيقة"
    )


class ReferencedArticleSummary(BaseModel):
    """ملخص مادة قانونية محال إليها داخل مادة أخرى (technical.md 3.4)."""

    article_id: int | None = None
    article_number: str
    original_text: str | None = None
    reference_type: str = "cross_reference"


class LegalArticleRead(BaseModel):
    """بيانات عرض المادة القانونية مع مصدرها والمواد المرتبطة بها."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    part_title: str | None = None
    chapter_title: str | None = None
    article_number: str
    version_number: int
    is_current_version: bool
    effective_from: date | None = None
    effective_to: date | None = None
    amendment_note: str | None = None
    original_text: str
    legal_principle: str | None = None
    referenced_articles: list[ReferencedArticleSummary] = Field(default_factory=list)


class LegalDocumentRead(BaseModel):
    """بيانات عرض الوثيقة التشريعية أو القضائية بالكامل."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    country: str
    doc_type: str
    law_category: str
    title: str
    official_number: str
    year: int
    court_name: str | None = None
    source_name: str
    source_url: str | None = None
    source_tier: int
    gazette_ref: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    status: str
    retrieved_at: date
    license_note: str | None = None
    articles_count: int = 0


class CitationInfo(BaseModel):
    """المصدر القانوني الموثق المرفق مع كل نتيجة بحث أو إجابة (requirements.md Feature 1)."""

    document_id: int
    article_id: int
    country: str
    doc_type: str
    law_title: str
    official_number: str
    year: int
    article_number: str
    version_number: int
    is_current_version: bool
    effective_from: date | None = None
    effective_to: date | None = None
    source_name: str
    source_url: str | None = None
    source_tier: int
    gazette_ref: str | None = None
    court_name: str | None = None


class LegalSearchResultItem(BaseModel):
    """عنصر نتيجة بحث قانوني واحد شامل النص، الفقرات المنقّحة (CRAG)، المصدر، والمواد المحال إليها."""

    score: float
    article_text: str
    refined_clauses: list[str] = Field(
        default_factory=list,
        description="الفقرات الدقيقة المستخلصة بعد مرحلة تنقيح المعرفة في CRAG",
    )
    relevance_grade: str = Field(
        default="relevant", description="تقييم CRAG للمادة: relevant | partial"
    )
    legal_principle: str | None = None
    citation: CitationInfo
    linked_articles: list[ReferencedArticleSummary] = Field(default_factory=list)


class LegalSearchResponse(BaseModel):
    """استجابة البحث في قاعدة بيانات القوانين باستخدام Corrective RAG (CRAG)."""

    query: str
    rewritten_query: str = ""
    normalized_query: str
    crag_initial_state: str = Field(
        default="correct", description="حالة التقييم الأولي في CRAG: correct | ambiguous | incorrect"
    )
    crag_final_state: str = Field(
        default="correct", description="حالة التقييم النهائي بعد المسار التصحيحي في CRAG"
    )
    corrective_action_taken: str = Field(
        default="none_needed_direct_refinement",
        description="الإجراء التصحيحي الذي اتخذه محرك CRAG",
    )
    confidence: float = 0.0
    total_results: int
    has_sufficient_sources: bool
    abstention_reason: str | None = None
    conflict_warning: str | None = None
    disclaimer: str
    results: list[LegalSearchResultItem]


class AgentQueryRequest(BaseModel):
    """طلب استشارة/بحث موجه إلى الـ Agent Orchestrator."""

    query: str = Field(..., min_length=3, description="سؤال المحامي أو وصف الواقعة القانونية")
    country: CountryCode | None = Field(default=None, description="الدولة: EG | SA | AE")
    law_category: str | None = Field(default=None, description="التصنيف الموضوعي للقانون")
    doc_type: DocType | None = Field(default=None, description="نوع الوثيقة")
    as_of_date: date | None = Field(default=None, description="تاريخ الواقعة للفلترة الزمنية")
    top_k: int = Field(default=5, ge=1, le=15)


class AgentStepTraceSchema(BaseModel):
    """تمثيل خطوة واحدة من سجل تتبع الـ Agent (Audit Trail)."""

    step_number: int
    action: str
    detail: str
    status: str


class AgentQueryResponse(BaseModel):
    """استجابة الـ Agent القانوني الموثقة بالكامل مع CRAG وGuardrails."""

    query: str
    sanitized_query: str
    selected_tool: str
    can_answer: bool
    answer: str
    crag_initial_state: str
    crag_final_state: str
    corrective_action_taken: str
    confidence: float
    citations_verified: bool
    verified_articles: list[str] = Field(default_factory=list)
    hallucinated_articles: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    citations: list[CitationInfo] = Field(default_factory=list)
    results: list[LegalSearchResultItem] = Field(default_factory=list)
    trace_steps: list[AgentStepTraceSchema] = Field(default_factory=list)
    model_used: str
    disclaimer: str

