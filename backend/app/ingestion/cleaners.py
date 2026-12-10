"""تنظيف ومعالجة النصوص القانونية العربية الخام قبل التقسيم الهيكلي (Ingestion Cleaners)."""

import re
from backend.app.utils.arabic import normalize_digits


# إزالة أرقام الصفحات المتكررة والترويسات الشائعة في الجريدة الرسمية والوقائع المصرية
_PAGE_HEADER_RE = re.compile(
    r"^\s*(?:الجريدة الرسمية|الوقائع المصرية|جريدة أم القرى)\s*[-–—]\s*العدد.*$",
    re.MULTILINE,
)
_PAGE_NUMBER_LINE_RE = re.compile(r"^\s*[-–—]?\s*\d+\s*[-–—]?\s*$", re.MULTILINE)


def clean_legal_text(raw_text: str) -> str:
    """تنظيف النص القانوني العربي مع الحفاظ على بنية الأبواب والفصول والمواد والفقرات."""
    if not raw_text:
        return ""

    text = normalize_digits(raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # إزالة ترويسات أعداد الجريدة الرسمية المتكررة وأرقام الصفحات المنفردة
    text = _PAGE_HEADER_RE.sub("", text)
    text = _PAGE_NUMBER_LINE_RE.sub("", text)

    # إزالة المسافات الزائدة داخل السطر الواحد مع الحفاظ على فواصل الأسطر للفقرات
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]

    cleaned_lines: list[str] = []
    blank_count = 0
    for line in lines:
        if not line:
            blank_count += 1
            if blank_count <= 1:
                cleaned_lines.append("")
        else:
            blank_count = 0
            cleaned_lines.append(line)

    return "\n".join(cleaned_lines).strip()

