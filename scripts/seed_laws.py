"""سكريبت تغذية قاعدة بيانات القوانين بنصوص تشريعية ومبادئ قضائية مرجعية (مصر، السعودية، الإمارات).

يتبع هذا السكريبت هيكل الـ Metadata المحدد في sources.md ومستويات الثقة (Source Tiers 1-3).
"""

from datetime import date
import json
from pathlib import Path
from sqlalchemy import select

from backend.app.db.session import SessionLocal, init_db
from backend.app.models.legal_db import LegalDocument
from backend.app.schemas.legal_schema import LegalArticleCreate, LegalDocumentCreate
from backend.app.services.knowledge_base_service import ingest_legal_document


SEED_DOCUMENTS: list[LegalDocumentCreate] = [
    # 1. مصر: القانون المدني المصري رقم 131 لسنة 1948 (Tier 1 - الوقائع المصرية)
    LegalDocumentCreate(
        country="EG",
        doc_type="law",
        law_category="مدني",
        title="القانون المدني المصري",
        official_number="131",
        year=1948,
        source_name="الوقائع المصرية (الجريدة الرسمية)",
        source_url="https://elpai.idsc.gov.eg",
        source_tier=1,
        gazette_ref="الوقائع المصرية - العدد 108 مكرر (أ) في 29 يوليو 1948",
        effective_from=date(1949, 10, 15),
        status="active",
        license_note="نص تشريعي رسمي منشور في الوقائع المصرية",
        articles=[
            LegalArticleCreate(
                part_title="الباب الأول: الالتزامات بوجه عام",
                chapter_title="الفصل الأول: العقد - آثار العقد",
                article_number="147",
                original_text=(
                    "1- العقد شريعة المتعاقدين، فلا يجوز نقضه ولا تعديله إلا باتفاق الطرفين، "
                    "أو للأسباب التي يقررها القانون.\n"
                    "2- ومع ذلك إذا طرأت حوادث استثنائية عامة لم يكن في الوسع توقعها وترتب على حدوثها "
                    "أن تنفيذ الالتزام التعاقدي، وإن لم يصبح مستحيلاً، صار مرهقاً للمدين بحيث يهدده "
                    "بخسارة فادحة، جاز للقاضي تبعاً للظروف وبعد الموازنة بين مصلحة الطرفين أن يرد "
                    "الالتزام المرهق إلى الحد المعقول. ويقع باطلاً كل اتفاق على خلاف ذلك."
                ),
                legal_principle="القوة الملزمة للعقد ونظرية الظروف الطارئة",
                keywords=["العقد شريعة المتعاقدين", "الظروف الطارئة", "فسخ", "تعديل العقد", "التزام مرهق"],
            ),
            LegalArticleCreate(
                part_title="الباب الأول: الالتزامات بوجه عام",
                chapter_title="الفصل الأول: العقد - آثار العقد",
                article_number="148",
                original_text=(
                    "1- يجب تنفيذ العقد طبقاً لما اشتمل عليه وبطريقة تتفق مع ما يوجبه حسن النية، "
                    "ومع عدم الإخلال بأحكام المادة 147 من هذا القانون.\n"
                    "2- ولا يقتصر العقد على إلزام المتعاقد بما ورد فيه، ولكن يتناول أيضاً ما هو من "
                    "مستلزماته، وفقاً للقانون والعرف والعدالة بحسب طبيعة الالتزام."
                ),
                legal_principle="وجوب تنفيذ العقود بحسن نية ومستلزمات العقد",
                keywords=["حسن النية", "تنفيذ العقد", "مستلزمات العقد", "العرف"],
            ),
            LegalArticleCreate(
                part_title="الباب الأول: الالتزامات بوجه عام",
                chapter_title="الفصل الأول: العقد - انحلال العقد",
                article_number="157",
                original_text=(
                    "1- في العقود الملزمة للجانبين، إذا لم يوف أحد المتعاقدين بالتزامه جاز للمتعاقد الآخر "
                    "بعد إعذاره المدين أن يطالب بتنفيذ العقد أو بفسخه، مع التعويض في الحالتين إن كان له مقتض.\n"
                    "2- ويجوز للقاضي أن يمنح المدين أجلاً إذا اقتضت الظروف ذلك، كما يجوز له أن يرفض الفسخ "
                    "إذا كان ما لم يوف به المدين قليل الأهمية بالنسبة إلى الالتزام في جملته."
                ),
                legal_principle="فسخ العقد للإخلال بالالتزام وضرورة الإعذار والتعويض",
                keywords=["فسخ العقد", "إعذار", "العقود الملزمة للجانبين", "تعويض", "إخلال تعاقدي"],
            ),
            LegalArticleCreate(
                part_title="الباب الأول: الالتزامات بوجه عام",
                chapter_title="الفصل الثالث: العمل غير المشروع - المسؤولية عن الأعمال الشخصية",
                article_number="163",
                original_text=(
                    "كل خطأ سبب ضرراً للغير يلزم من ارتكبه بالتعويض."
                ),
                legal_principle="القاعدة العامة في المسؤولية التقصيرية (الخطأ والضرر وعلاقة السببية)",
                keywords=["مسؤولية تقصيرية", "خطأ", "ضرر", "تعويض", "عمل غير مشروع"],
            ),
            LegalArticleCreate(
                part_title="الباب الثاني: آثار الالتزام",
                chapter_title="التنفيذ بطريق التعويض",
                article_number="224",
                original_text=(
                    "1- لا يكون التعويض الاتفاقي مستحقاً إذا أثبت المدين أن الدائن لم يلحقه أي ضرر.\n"
                    "2- ويجوز للقاضي أن يخفض هذا التعويض إذا أثبت المدين أن التقدير كان مبالغاً فيه إلى درجة كبيرة، "
                    "أو أن الالتزام الأصلي قد نفذ في جزء منه.\n"
                    "3- ويقع باطلاً كل اتفاق يخالف أحكام الفقرتين السابقتين."
                ),
                legal_principle="سلطة القاضي في تخفيض الشرط الجزائي المبالغ فيه أو إلغائه عند انعدام الضرر",
                keywords=["الشرط الجزائي", "التعويض الاتفاقي", "تخفيض التعويض", "ضرر"],
            ),
        ],
    ),
    # 2. مصر: مبدأ قضائي من محكمة النقض المصرية (Tier 3 - cc.gov.eg)
    LegalDocumentCreate(
        country="EG",
        doc_type="principle",
        law_category="مدني",
        title="مبدأ محكمة النقض بشأن الشرط الجزائي وسلطة القاضي في تخفيضه",
        official_number="طعن رقم 4812",
        year=2021,
        court_name="محكمة النقض المصرية - الدوائر المدنية",
        source_name="بوابة محكمة النقض المصرية",
        source_url="https://cc.gov.eg",
        source_tier=3,
        effective_from=date(2021, 5, 18),
        status="active",
        license_note="مبدأ قضائي منشور على البوابة الرسمية لمحكمة النقض المصرية",
        articles=[
            LegalArticleCreate(
                part_title="المبادئ المدنية",
                chapter_title="التعويض الاتفاقي (الشرط الجزائي)",
                article_number="1",
                original_text=(
                    "المقرر في قضاء محكمة النقض أن وجود الشرط الجزائي في العقد يفترض معه تحقق الضرر "
                    "وتناسب التعويض، إلا أن هذا الافتراض غير قاطع، فيجوز للمدين إثبات عدم وقوع ضرر للدائن "
                    "أو أن التقدير كان مبالغاً فيه إلى درجة كبيرة وفقاً للمادة 224 من القانون المدني."
                ),
                legal_principle="قرينة الضرر في الشرط الجزائي قابلة لإثبات العكس من المدين",
                keywords=["شرط جزائي", "محكمة النقض", "تخفيض الشرط الجزائي", "عبء الإثبات"],
            )
        ],
    ),
    # 3. السعودية: نظام المعاملات المدنية السعودي (Tier 1 - جريدة أم القرى)
    LegalDocumentCreate(
        country="SA",
        doc_type="law",
        law_category="مدني",
        title="نظام المعاملات المدنية السعودي",
        official_number="م/191",
        year=2023,
        source_name="جريدة أم القرى وهيئة الخبراء بمجلس الوزراء",
        source_url="https://uqn.gov.sa",
        source_tier=1,
        gazette_ref="جريدة أم القرى - العدد 4989 بتاريخ 1444/12/01هـ",
        effective_from=date(2023, 12, 16),
        status="active",
        license_note="نص نظامي رسمي منشور في جريدة أم القرى",
        articles=[
            LegalArticleCreate(
                part_title="الباب الأول: مصادر الالتزام",
                chapter_title="الفصل الأول: العقد - آثار العقد",
                article_number="94",
                original_text=(
                    "1- إذا تم العقد صحيحاً لازماً فلا يجوز لأحد المتعاقدين الرجوع فيه ولا تعديله ولا فسخه "
                    "إلا بالتراضي أو التقاضي أو بمقتضى نص نظامي.\n"
                    "2- يجب تنفيذ العقد طبقاً لما اشتمل عليه وبما يتفق مع حسن النية."
                ),
                legal_principle="لزوم العقد الصحيح وتنفيذه بحسن نية في النظام السعودي",
                keywords=["نظام المعاملات المدنية", "لزوم العقد", "فسخ العقد", "حسن النية"],
            )
        ],
    ),
    # 4. الإمارات: مرسوم بقانون اتحادي بشأن تنظيم علاقات العمل (Tier 2 - منصة تشريعات الإمارات)
    LegalDocumentCreate(
        country="AE",
        doc_type="decree",
        law_category="عمالي",
        title="مرسوم بقانون اتحادي بشأن تنظيم علاقات العمل",
        official_number="33",
        year=2021,
        source_name="منصة تشريعات الإمارات - الأمانة العامة لمجلس الوزراء",
        source_url="https://uaelegislation.gov.ae/ar",
        source_tier=2,
        gazette_ref="الجريدة الرسمية الاتحادية - العدد 712 ملحق",
        effective_from=date(2022, 2, 2),
        status="active",
        license_note="منصة تشريعات الإمارات الرسمية",
        articles=[
            LegalArticleCreate(
                part_title="انتهاء عقد العمل ومكافأة نهاية الخدمة",
                chapter_title="الإنذار بإنهاء عقد العمل",
                article_number="43",
                original_text=(
                    "يجوز لأي من طرفي عقد العمل إنهاء العقد لأي سبب مشروع، شريطة إنذار الطرف الآخر كتابة، "
                    "والاستمرار في تنفيذ العقد خلال مدة الإنذار التي لا تقل عن (30) ثلاثين يوماً ولا تزيد على (90) تسعين يوماً."
                ),
                legal_principle="مدة الإنذار القانونية لإنهاء عقد العمل في القانون الإماراتي",
                keywords=["عقد العمل", "مدة الإنذار", "إنهاء الخدمة", "قانون العمل الإماراتي"],
            )
        ],
    ),
]


def seed_initial_laws() -> int:
    """حفظ ملف البيانات الخام في data/raw/ وتغذية قاعدة بيانات القوانين إذا كانت فارغة."""
    init_db()

    # حفظ نسخة JSON في data/raw/initial_laws.json للتوثيق والـ Ingestion
    raw_path = Path("data/raw/initial_laws.json")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_data = [doc.model_dump(mode="json") for doc in SEED_DOCUMENTS]
    raw_path.write_text(json.dumps(raw_data, ensure_ascii=False, indent=2), encoding="utf-8")

    inserted_count = 0
    with SessionLocal() as db:
        for doc_payload in SEED_DOCUMENTS:
            exists = db.scalars(
                select(LegalDocument).where(
                    LegalDocument.country == doc_payload.country,
                    LegalDocument.official_number == doc_payload.official_number,
                    LegalDocument.year == doc_payload.year,
                )
            ).first()
            if exists is None:
                ingest_legal_document(db, doc_payload)
                inserted_count += 1

    return inserted_count


if __name__ == "__main__":
    count = seed_initial_laws()
    print(f"Seeded {count} new legal documents into the Legal Database.")

