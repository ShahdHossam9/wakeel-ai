"""أدوات تطبيع ومعالجة النصوص القانونية العربية واستخراج الإحالات بين المواد.

يعالج هذا الملف المشاكل المذكورة في technical.md (القسم 2.1 والقسم 3.4):
- توحيد أشكال الهمزات (أ / إ / آ / ٱ -> ا)
- توحيد التاء المربوطة والهاء (ة -> ه) والألف المقصورة والياء (ى -> ي)
- إزالة التشكيل والتطويل (الكشيدة)
- توحيد الأرقام الهندية (٠-٩) إلى أرقام قياسية (0-9)
- استخراج أرقام المواد المحال إليها داخل النص القانوني تلقائياً
"""

import re

# خريطة تحويل الأرقام الهندية/الفارسية إلى أرقام عربية قياسية (0-9)
_DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# علامات التشكيل العربية والتطويل
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0617-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")

# أنماط استخراج الإحالات للمواد القانونية (مثل: المادة 50، المادة (148)، المادتين 163 و 164، المواد 10، 11، 12)
_SINGLE_ARTICLE_REF_RE = re.compile(
    r"(?:الماد(?:ة|تين|تان)|بالماد(?:ة|تين)|للماد(?:ة|تين)|مادة)\s*\(?\s*(\d+(?:\s*مكرر(?:\s*[أ-ي])?)?)\s*\)?"
)
_MULTI_ARTICLE_REF_RE = re.compile(
    r"(?:المواد|والمادتين|المادتين|المادتان)\s+([\d\s،,و()]+)"
)


def normalize_digits(text: str) -> str:
    """تحويل الأرقام الهندية (٠-٩) إلى أرقام قياسية (0-9)."""
    if not text:
        return ""
    return text.translate(_DIGIT_TRANSLATION)


def normalize_arabic_text(text: str, *, unify_ta_marbuta: bool = True) -> str:
    """تطبيع النص العربي لأغراض الفهرسة والبحث القانوني الدقيق.

    يُحفظ النص الأصلي (`original_text`) في قاعدة البيانات للعرض والاستشهاد،
    بينما يُستخدم النص المطبّع (`normalized_text`) في البحث.
    """
    if not text:
        return ""

    # 1. توحيد الأرقام
    normalized = normalize_digits(text)

    # 2. إزالة التشكيل والتطويل
    normalized = _ARABIC_DIACRITICS_RE.sub("", normalized)

    # 3. توحيد أشكال الألف والهمزات
    normalized = re.sub(r"[أإآٱ]", "ا", normalized)

    # 4. توحيد الألف المقصورة والياء
    normalized = normalized.replace("ى", "ي")

    # 5. توحيد الهمزة على واو وياء عند الحاجة أو التاء المربوطة
    if unify_ta_marbuta:
        normalized = normalized.replace("ة", "ه")

    # 6. توحيد المسافات وعلامات الترقيم
    normalized = re.sub(r"[^\w\s\d/.-]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    return normalized


def extract_article_references(text: str, self_article_number: str | None = None) -> list[str]:
    """استخراج أرقام المواد القانونية المُحال إليها داخل نص المادة (technical.md 3.4).

    مثال:
        "مع عدم الإخلال بأحكام المادة (50) والمادتين 148 و149 من هذا القانون"
        -> ["50", "148", "149"]
    """
    if not text:
        return []

    clean_text = normalize_digits(text)
    refs: list[str] = []

    for match in _SINGLE_ARTICLE_REF_RE.finditer(clean_text):
        art_num = re.sub(r"\s+", " ", match.group(1)).strip()
        if art_num and art_num != self_article_number and art_num not in refs:
            refs.append(art_num)

    for match in _MULTI_ARTICLE_REF_RE.finditer(clean_text):
        segment = match.group(1)
        for num in re.findall(r"\d+", segment):
            if num != self_article_number and num not in refs:
                refs.append(num)

    return refs

