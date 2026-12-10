"""تحليل المستندات المرفوعة وتقسيمها إلى بنود/صفحات مع فحص جودة الـ OCR للعربية.

يعالج هذا الملف المتطلبات الواردة في technical.md (القسم 3.2 والقسم 3.5):
- تقييم نسبة ثقة النص المستخرج بالـ OCR (ocr_confidence) وتنبيه المحامي عند انخفاض الجودة.
- تقسيم المستند إلى بنود أو فقرات مرقمة مع الاحتفاظ برقم الصفحة/البند لربط كل مخاطرة بمكانها الأصلي.
"""

from dataclasses import dataclass, field
import re
from backend.app.utils.arabic import normalize_digits


@dataclass
class ParsedSegment:
    """بند أو فقرة أو صفحة مستخرجة من المستند مع مرجع مكانها الأصلي."""

    reference_label: str  # مثال: "البند (4) - صفحة 1" أو "الفقرة (2)"
    page_number: int
    clause_number: str | None
    text: str


@dataclass
class ParsedDocument:
    """المستند القانوني بعد تحليله وفحص جودة نصه."""

    raw_text: str
    ocr_confidence: float
    is_low_ocr_confidence: bool
    ocr_warning: str | None
    total_pages: int
    segments: list[ParsedSegment] = field(default_factory=list)


_CLAUSE_START_RE = re.compile(
    r"^\s*(?:البند|بند|مادة|المادة)\s*\(?\s*([الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+]+)\s*\)?\s*[:\-–—]?\s*(.*)$"
)
_NUMBERED_ITEM_RE = re.compile(r"^\s*(\d+)\s*[\-–—.)]\s*(.+)$")


def evaluate_ocr_confidence(text: str) -> tuple[float, bool, str | None]:
    """حساب مؤشر جودة وثقة النص العربي المستخرج (OCR Confidence Score).

    يكتشف الرموز المشوهة أو الحروف المقطعة أو غياب الأحرف العربية السليمة (technical.md 3.2).
    """
    if not text or not text.strip():
        return 0.0, True, "المستند فارغ أو تعذر استخراج أي نص مقروء منه."

    clean = text.strip()
    total_chars = len(clean)
    arabic_chars = len(re.findall(r"[\u0600-\u06FF]", clean))
    garbled_chars = len(re.findall(r"[~^`¤¦§¨©«¬®¯±²³´¶¸¹º¼½¾¿]", clean))
    isolated_single_letters = len(re.findall(r"(?<=\s)[\u0621-\u064A](?=\s)", clean))

    arabic_ratio = arabic_chars / max(1, total_chars)
    garbled_ratio = garbled_chars / max(1, total_chars)
    isolated_ratio = isolated_single_letters / max(1, len(clean.split()))

    score = 0.96
    if arabic_ratio < 0.35:
        score -= 0.35
    if garbled_ratio > 0.01:
        score -= min(0.5, garbled_ratio * 10)
    if isolated_ratio > 0.25:
        score -= 0.30

    score = round(max(0.1, min(1.0, score)), 2)
    is_low = score < 0.70
    warning = (
        f"تنبيه جودة المسح الضوئي (Low OCR Confidence = {int(score * 100)}%): "
        "يحتوي المستند على حروف مشوهة أو مقطعة؛ يُرجى المراجعة البشرية الدقيقة للنص الأصلي وعدم الاعتماد عليه في الاستشهاد المباشر."
        if is_low
        else None
    )
    return score, is_low, warning


def parse_legal_document_content(raw_text: str, *, chars_per_page: int = 1800) -> ParsedDocument:
    """تقسيم المستند القانوني إلى بنود وفقرات مربوطة بأرقام البنود والصفحات."""
    norm_digits_text = normalize_digits(raw_text or "")
    ocr_conf, is_low, warning = evaluate_ocr_confidence(norm_digits_text)

    if not norm_digits_text.strip():
        return ParsedDocument(
            raw_text="",
            ocr_confidence=ocr_conf,
            is_low_ocr_confidence=is_low,
            ocr_warning=warning,
            total_pages=0,
            segments=[],
        )

    lines = [ln.strip() for ln in norm_digits_text.splitlines() if ln.strip()]
    segments: list[ParsedSegment] = []
    char_cursor = 0

    for idx, line in enumerate(lines, start=1):
        page_no = (char_cursor // chars_per_page) + 1
        char_cursor += len(line) + 1

        clause_match = _CLAUSE_START_RE.match(line)
        num_match = _NUMBERED_ITEM_RE.match(line)

        if clause_match:
            c_num = clause_match.group(1).strip()
            ref_label = f"البند ({c_num}) - صفحة {page_no}"
            segments.append(
                ParsedSegment(
                    reference_label=ref_label,
                    page_number=page_no,
                    clause_number=c_num,
                    text=line,
                )
            )
        elif num_match:
            c_num = num_match.group(1).strip()
            ref_label = f"البند ({c_num}) - صفحة {page_no}"
            segments.append(
                ParsedSegment(
                    reference_label=ref_label,
                    page_number=page_no,
                    clause_number=c_num,
                    text=line,
                )
            )
        else:
            ref_label = f"الفقرة ({idx}) - صفحة {page_no}"
            segments.append(
                ParsedSegment(
                    reference_label=ref_label,
                    page_number=page_no,
                    clause_number=None,
                    text=line,
                )
            )

    total_pages = max(1, (char_cursor // chars_per_page) + 1)
    return ParsedDocument(
        raw_text=norm_digits_text,
        ocr_confidence=ocr_conf,
        is_low_ocr_confidence=is_low,
        ocr_warning=warning,
        total_pages=total_pages,
        segments=segments,
    )

