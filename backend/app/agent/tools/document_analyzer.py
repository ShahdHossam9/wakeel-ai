"""أداة تحليل العقود والمستندات القانونية واستخراج المخاطر (Document Analyzer Tool - Feature 3).

تنفذ المتطلبات الوظيفية في requirements.md (Feature 3) وtechnical.md (3.2 & 3.5):
- فحص جودة النص والـ OCR (ocr_confidence) وتنبيه المحامي عند انخفاض الثقة.
- استخراج: الأطراف، التواريخ، الالتزامات، الشروط الجزائية، وبنود الفسخ والإنهاء.
- كشف البنود الخطرة أو الباطلة أو الغامضة وترتيبها حسب الأهمية (high | medium | low).
- ربط كل بند مستخرج وكل مخاطرة بمكانها الدقيق في المستند الأصلي (رقم البند / الصفحة).
- ربط المخاطر بالسند القانوني الحامي من محرك CRAG (مثل بطلان الاتفاق على حرمان القاضي من تخفيض الشرط الجزائي - المادة 224).
"""

from dataclasses import dataclass, field
import re
from typing import Literal
from sqlalchemy.orm import Session

from backend.app.agent.guardrails import detect_prompt_injection
from backend.app.config import settings
from backend.app.ingestion.parsers.document_parser import (
    ParsedDocument,
    parse_legal_document_content,
)
from backend.app.rag.crag import run_corrective_rag
from backend.app.schemas.legal_schema import CitationInfo


RiskSeverity = Literal["high", "medium", "low"]


@dataclass
class ExtractedClauseItem:
    """عنصر مستخرج من المستند (التزام، شرط جزائي، بند إنهاء) مربوط بمكانه الأصلي."""

    category: str
    location_ref: str
    text: str


@dataclass
class DetectedLegalRisk:
    """مخاطرة قانونية مكتشفة في العقد مربوطة برقم البند/الصفحة والسند القانوني من CRAG."""

    severity: RiskSeverity
    title: str
    location_ref: str
    clause_excerpt: str
    risk_explanation: str
    recommendation: str
    governing_citation: CitationInfo | None = None


@dataclass
class DocumentAnalysisResult:
    """التقرير النهائي لتحليل المستند القانوني."""

    ocr_confidence: float
    is_low_ocr_confidence: bool
    ocr_warning: str | None
    total_pages: int
    parties: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    obligations: list[ExtractedClauseItem] = field(default_factory=list)
    penalty_clauses: list[ExtractedClauseItem] = field(default_factory=list)
    termination_clauses: list[ExtractedClauseItem] = field(default_factory=list)
    risks: list[DetectedLegalRisk] = field(default_factory=list)
    executive_summary: str = ""
    disclaimer: str = settings.legal_disclaimer


_DATE_RE = re.compile(
    r"\b(?:\d{4}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{1,2}\s+(?:يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر)\s+\d{4})\b"
)

# قواعد فحص المخاطر التعاقدية وربطها باستعلامات CRAG للحصول على السند القانوني الرسمي
_RISK_RULES: list[dict[str, str]] = [
    {
        "severity": "high",
        "triggers": "غير قابل للتخفيض|بدون رقابة القضاء|لا يخضع لرقابة القضاء|نهائي وبات غير قابل للتعديل|تعويض اتفاقي نهائي",
        "title": "شرط جزائي مبالغ فيه مع محاولة سلبه من رقابة القضاء",
        "explanation": (
            "يتضمن البند شرطاً يقضي بعدم خضوع التعويض الاتفاقي (الشرط الجزائي) لرقابة القاضي أو منعه من تخفيضه، "
            "وهو شرط باطل لمخالفته للنظام العام."
        ),
        "recommendation": "تعديل البند ليتوافق مع سلطة القاضي في تخفيض الشرط الجزائي إذا ثبت عدم وقوع ضرر أو المبالغة في التقدير.",
        "crag_query": "تخفيض الشرط الجزائي المبالغ فيه ويقع باطلاً كل اتفاق يخالف ذلك المادة 224",
    },
    {
        "severity": "high",
        "triggers": "بالإرادة المنفردة|دون موافقة الطرف الثاني|يحق للطرف الأول وحده تعديل|تعديل الأسعار منفرداً",
        "title": "منح طرف واحد سلطة تعديل العقد أو الالتزامات بالإرادة المنفردة",
        "explanation": "يتيح هذا البند لأحد المتعاقدين تعديل بنود العقد أو الأسعار منفرداً بالمخالفة لقاعدة العقد شريعة المتعاقدين.",
        "recommendation": "اشتراط الاتفاق الكتابي المتبادل بين الطرفين لأي تعديل في نطاق الالتزامات أو المقابل المالي.",
        "crag_query": "العقد شريعة المتعاقدين فلا يجوز نقضه ولا تعديله إلا باتفاق الطرفين المادة 147",
    },
    {
        "severity": "medium",
        "triggers": "مفسوخاً من تلقاء نفسه دون حاجة إلى إنذار|دون حاجة إلى إعذار|فسخ فوري دون إخطار",
        "title": "شرط فاسخ صريح يسقط حق الإعذار والمهلة القضائية",
        "explanation": "يحرم هذا البند الطرف المدين من فرصة تدارك الإخلال عبر الإعذار الرسمي ومن سلطة القاضي في منحه أجلاً للتنفيذ.",
        "recommendation": "إضافة مهلة إخطار كتابي (مثلاً 15 أو 30 يوماً) لتصحيح الإخلال قبل وقوع الفسخ.",
        "crag_query": "فسخ العقد بعد إعذاره المدين في العقود الملزمة للجانبين المادة 157",
    },
    {
        "severity": "medium",
        "triggers": "غير مسؤول عن أي ضرر|يعفى من أي مسؤولية|يتنازل عن أي تعويض مستقبلي",
        "title": "شرط إعفاء مفرط من المسؤولية عن الضرر",
        "explanation": "يتضمن البند إعفاءً عاماً ومطلقاً من المسؤولية والتعويض عن الأخطاء والأضرار.",
        "recommendation": "تقييد شرط الإعفاء بحيث لا يشمل الخطأ الجسيم أو الغش أو الإخلال بالالتزامات الجوهرية.",
        "crag_query": "كل خطأ سبب ضرراً للغير يلزم من ارتكبه بالتعويض المسؤولية التقصيرية المادة 163",
    },
]


def analyze_legal_document(
    db: Session,
    document_text: str,
    *,
    country: str | None = "EG",
) -> DocumentAnalysisResult:
    """تحليل عقد أو مستند قانوني واستخراج الالتزامات والمخاطر وربطها برقم البند/الصفحة والسند القانوني."""
    if detect_prompt_injection(document_text):
        raise ValueError(
            "تم إيقاف التحليل بواسطة طبقة الحماية (Guardrail): المستند يحتوي على تعليمات حقن أوامر (Prompt Injection)."
        )

    parsed: ParsedDocument = parse_legal_document_content(document_text)

    parties: list[str] = []
    dates: list[str] = list(dict.fromkeys(_DATE_RE.findall(parsed.raw_text)))
    obligations: list[ExtractedClauseItem] = []
    penalty_clauses: list[ExtractedClauseItem] = []
    termination_clauses: list[ExtractedClauseItem] = []
    risks: list[DetectedLegalRisk] = []

    for seg in parsed.segments:
        txt = seg.text
        # 1. استخراج الأطراف
        if any(k in txt for k in ["الطرف الأول", "الطرف الثاني", "أولاً:", "ثانياً:", "صاحب العمل", "المستأجر", "المؤجر"]):
            parties.append(f"{seg.reference_label}: {txt}")

        # 2. استخراج الالتزامات
        if any(k in txt for k in ["يلتزم", "يتعهد", "تقع على عاتق", "يجب على"]):
            obligations.append(
                ExtractedClauseItem(
                    category="obligation",
                    location_ref=seg.reference_label,
                    text=txt,
                )
            )

        # 3. استخراج الشروط الجزائية
        if any(k in txt for k in ["شرط جزائي", "تعويض اتفاقي", "غرامة تأخير", "غرامة مالية"]):
            penalty_clauses.append(
                ExtractedClauseItem(
                    category="penalty_clause",
                    location_ref=seg.reference_label,
                    text=txt,
                )
            )

        # 4. استخراج بنود الفسخ والإنهاء
        if any(k in txt for k in ["فسخ", "مفسوخاً", "إنهاء العقد", "انهاء العقد", "انتهاء العقد"]):
            termination_clauses.append(
                ExtractedClauseItem(
                    category="termination_clause",
                    location_ref=seg.reference_label,
                    text=txt,
                )
            )

        # 5. فحص المخاطر القانونية في البند وربطها بمكانها الأصلي + استرجاع السند من CRAG
        for rule in _RISK_RULES:
            if re.search(rule["triggers"], txt):
                crag_res = run_corrective_rag(
                    db=db,
                    query=rule["crag_query"],
                    country=country,
                    top_k=1,
                )
                gov_cit = crag_res.results[0].citation if crag_res.results else None
                risks.append(
                    DetectedLegalRisk(
                        severity=rule["severity"],  # type: ignore[arg-type]
                        title=rule["title"],
                        location_ref=seg.reference_label,
                        clause_excerpt=txt,
                        risk_explanation=rule["explanation"],
                        recommendation=rule["recommendation"],
                        governing_citation=gov_cit,
                    )
                )

    # ترتيب المخاطر حسب الخطورة (high -> medium -> low)
    severity_order = {"high": 0, "medium": 1, "low": 2}
    risks.sort(key=lambda r: severity_order.get(r.severity, 3))

    high_count = sum(1 for r in risks if r.severity == "high")
    med_count = sum(1 for r in risks if r.severity == "medium")
    summary = (
        f"تم تحليل المستند ({parsed.total_pages} صفحة، دقة النص/OCR: {int(parsed.ocr_confidence * 100)}%). "
        f"تم استخراج ({len(obligations)}) التزامات، ({len(penalty_clauses)}) شروط جزائية، "
        f"و({len(termination_clauses)}) بنود إنهاء/فسخ. "
        f"تم رصد ({len(risks)}) مخاطر قانونية ({high_count} عالية الخطورة، {med_count} متوسطة الخطورة)."
    )

    return DocumentAnalysisResult(
        ocr_confidence=parsed.ocr_confidence,
        is_low_ocr_confidence=parsed.is_low_ocr_confidence,
        ocr_warning=parsed.ocr_warning,
        total_pages=parsed.total_pages,
        parties=parties,
        dates=dates,
        obligations=obligations,
        penalty_clauses=penalty_clauses,
        termination_clauses=termination_clauses,
        risks=risks,
        executive_summary=summary,
    )

