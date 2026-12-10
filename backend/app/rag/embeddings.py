"""توليد متجهات الـ Embeddings وحساب التشابه الدلالي (Cosine Similarity) للنصوص القانونية العربية."""

import hashlib
import math
from backend.app.utils.arabic import normalize_arabic_text

EMBEDDING_DIM = 128

# مجموعات المفاهيم القانونية المترادفة لتوحيد التمثيل الدلالي بين العامية والفصحى القانونية
_LEGAL_CONCEPT_CLUSTERS: list[tuple[str, list[str]]] = [
    ("concept_contract_binding", ["عقد", "شريعه", "متعاقدين", "نقضه", "تعديله", "اتفاق", "لزوم", "رجوع"]),
    ("concept_emergency_circumstances", ["ظروف", "طارئه", "استثنائيه", "مرهق", "خساره", "فادحه", "قوه", "قاهره"]),
    ("concept_good_faith", ["حسن", "النيه", "تنفيذ", "مستلزماته", "عرف", "عداله"]),
    ("concept_termination_breach", ["فسخ", "اخلال", "اعذار", "انذار", "ملزمه", "للجانبين", "يمتنع", "ملتزمش"]),
    ("concept_tort_compensation", ["خطا", "ضرر", "تعويض", "مسؤوليه", "تقصيريه", "عمل", "غير", "مشروع"]),
    ("concept_penalty_clause", ["شرط", "جزائي", "اتفاقي", "مبالغ", "تخفيض", "القاضي", "تقدير", "غرامه"]),
    ("concept_labor_termination", ["عمل", "عامل", "صاحب", "انهاء", "فصل", "تعسفي", "مهله", "اخطار", "ثلاثين", "طردني", "مشاني"]),
    ("concept_lease_eviction", ["ايجار", "مستاجر", "مؤجر", "اخلاء", "اجره", "عين", "مؤجره", "امتداد"]),
]


def compute_text_embedding(text: str) -> list[float]:
    """حساب متجه Embedding دلالي للنص القانوني العربي (يدعم المفاهيم القانونية والـ Character/Word N-grams)."""
    norm = normalize_arabic_text(text)
    if not norm:
        return [0.0] * EMBEDDING_DIM

    vec = [0.0] * EMBEDDING_DIM
    tokens = norm.split()

    # 1. أبعاد المفاهيم القانونية الدلالية (أول 16 بعداً)
    for idx, (_, keywords) in enumerate(_LEGAL_CONCEPT_CLUSTERS):
        if idx >= 16:
            break
        hits = sum(1 for kw in keywords if kw in norm)
        if hits > 0:
            vec[idx] = min(3.0, 1.2 + 0.5 * hits)

    # 2. أبعاد الكلمات والجذور التقريبية والـ Character N-grams (باقي الأبعاد 16..127)
    for token in tokens:
        if len(token) < 2:
            continue
        # الكلمة الكاملة
        h_word = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
        slot = 16 + (h_word % (EMBEDDING_DIM - 16))
        vec[slot] += 1.0

        # بادئة/جذر تقريبي من 3-4 حروف للتعامل مع اللواحق والضمائر العربية
        stem = token[2:] if token.startswith("ال") and len(token) > 4 else token
        if len(stem) >= 3:
            prefix = stem[:4]
            h_stem = int(hashlib.md5(prefix.encode("utf-8")).hexdigest(), 16)
            stem_slot = 16 + (h_stem % (EMBEDDING_DIM - 16))
            vec[stem_slot] += 0.75

    # تطبيع المتجه لطول الوحدة (L2 Normalization)
    norm_val = math.sqrt(sum(v * v for v in vec))
    if norm_val > 0:
        vec = [round(v / norm_val, 6) for v in vec]

    return vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """حساب جيب تمام الزاوية (Cosine Similarity) بين متجهين."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))

