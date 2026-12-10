"""اختبارات الوحدة لقاعدة بيانات القوانين والتطبيع العربي وتتبع النسخ ومستوى الثقة (Source Tier)."""

from datetime import date
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.schemas.legal_schema import LegalArticleCreate, LegalDocumentCreate
from backend.app.services.knowledge_base_service import (
    add_or_amend_article,
    get_article_with_references,
    ingest_legal_document,
    search_legal_database,
    verify_citation_exists,
)
from backend.app.utils.arabic import (
    extract_article_references,
    normalize_arabic_text,
    normalize_digits,
)


@pytest.fixture()
def db_session() -> Session:
    """إنشاء قاعدة بيانات قوانين في الذاكرة (In-Memory SQLite) لكل اختبار."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, class_=Session)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


def test_arabic_normalization_and_digits() -> None:
    """اختبار توحيد الهمزات والتاء المربوطة والألف المقصورة وإزالة التشكيل وتحويل الأرقام الهندية."""
    raw = "المَادَّةُ (١٤٧): إِنَّ الإِخْلَالَ بِالْتِزَامٍ تَعَاقُدِيٍّ يَقْتَضِي التَّعْوِيضَ!"
    norm = normalize_arabic_text(raw)
    assert "147" in norm
    assert "ان الاخلال بالتزام تعاقدي يقتضي التعويض" in norm
    assert normalize_digits("طعن رقم ٤٨١٢ لسنة ٢٠٢١") == "طعن رقم 4812 لسنة 2021"


def test_extract_article_references() -> None:
    """اختبار استخراج أرقام المواد المحال إليها داخل نص المادة (technical.md 3.4)."""
    text = "مع عدم الإخلال بأحكام المادة (50) والمادتين 147 و 148 من هذا القانون."
    refs = extract_article_references(text, self_article_number="149")
    assert refs == ["50", "147", "148"]


def test_ingest_and_auto_cross_references(db_session: Session) -> None:
    """اختبار إدخال قانون واسترجاع المادة المحال إليها تلقائياً عند طلب المادة الأصلية."""
    doc_payload = LegalDocumentCreate(
        country="EG",
        doc_type="law",
        law_category="مدني",
        title="القانون المدني المصري",
        official_number="131",
        year=1948,
        source_name="الوقائع المصرية",
        source_tier=1,
        effective_from=date(1949, 10, 15),
        articles=[
            LegalArticleCreate(
                article_number="147",
                original_text="العقد شريعة المتعاقدين، فلا يجوز نقضه ولا تعديله إلا باتفاق الطرفين.",
            ),
            LegalArticleCreate(
                article_number="148",
                original_text="يجب تنفيذ العقد بحسن نية ومع عدم الإخلال بأحكام المادة 147 من هذا القانون.",
            ),
        ],
    )
    doc = ingest_legal_document(db_session, doc_payload)

    art_148 = get_article_with_references(db_session, doc.id, "148")
    assert art_148 is not None
    assert len(art_148.referenced_articles) == 1
    assert art_148.referenced_articles[0].article_number == "147"
    assert "العقد شريعة المتعاقدين" in (art_148.referenced_articles[0].original_text or "")


def test_article_versioning_and_as_of_date_filtering(db_session: Session) -> None:
    """اختبار تتبع نسخ المادة القانونية قبل وبعد التعديل واسترجاع النسخة السارية وقت الواقعة (technical.md 1.2)."""
    doc = ingest_legal_document(
        db_session,
        LegalDocumentCreate(
            country="EG",
            doc_type="law",
            law_category="إيجارات",
            title="قانون الإيجارات",
            official_number="4",
            year=1996,
            source_name="الجريدة الرسمية",
            source_tier=1,
            effective_from=date(1996, 1, 31),
            articles=[
                LegalArticleCreate(
                    article_number="10",
                    original_text="النص الأصلي للمادة 10 قبل تعديل سنة 2020: مدة الإنذار خمسة عشر يوماً.",
                    effective_from=date(1996, 1, 31),
                )
            ],
        ),
    )

    # إدخال تعديل تشريعي على المادة 10 يسري من 2020-07-01
    add_or_amend_article(
        db_session,
        doc.id,
        LegalArticleCreate(
            article_number="10",
            original_text="النص المعدل للمادة 10 بعد تعديل سنة 2020: مدة الإنذار ثلاثون يوماً.",
            effective_from=date(2020, 7, 1),
            amendment_note="معدلة بالقانون رقم 15 لسنة 2020",
        ),
    )

    # 1. الاستعلام الافتراضي يرجع النسخة السارية حالياً (النسخة 2)
    current = get_article_with_references(db_session, doc.id, "10")
    assert current is not None
    assert current.version_number == 2
    assert current.is_current_version is True
    assert "ثلاثون يوماً" in current.original_text

    # 2. الاستعلام بتاريخ واقعة قديمة (2018) يرجع النسخة الأولى السارية وقتها!
    historical = get_article_with_references(
        db_session, doc.id, "10", as_of_date=date(2018, 5, 10)
    )
    assert historical is not None
    assert historical.version_number == 1
    assert historical.is_current_version is False
    assert "خمسة عشر يوماً" in historical.original_text


def test_source_tier_hierarchy_and_citation_verification(db_session: Session) -> None:
    """اختبار أولوية الجريدة الرسمية (Tier 1) واستبعاد المصادر غير الرسمية (Tier 5) والتحقق من الاستشهاد."""
    # مصدر رسمي (Tier 1)
    ingest_legal_document(
        db_session,
        LegalDocumentCreate(
            country="SA",
            doc_type="law",
            law_category="مدني",
            title="نظام المعاملات المدنية",
            official_number="م/191",
            year=2023,
            source_name="جريدة أم القرى",
            source_tier=1,
            articles=[
                LegalArticleCreate(
                    article_number="94",
                    original_text="يجب تنفيذ العقد طبقاً لما اشتمل عليه وبما يتفق مع حسن النية.",
                )
            ],
        ),
    )

    # مصدر غير رسمي (Tier 5 - موقع تجميعي)
    ingest_legal_document(
        db_session,
        LegalDocumentCreate(
            country="SA",
            doc_type="law",
            law_category="مدني",
            title="مقال غير رسمي عن العقود",
            official_number="999",
            year=2023,
            source_name="موقع تجميعي غير رسمي",
            source_tier=5,
            articles=[
                LegalArticleCreate(
                    article_number="1",
                    original_text="يجب تنفيذ العقد طبقاً لما اشتمل عليه وبما يتفق مع حسن النية.",
                )
            ],
        ),
    )

    # البحث الرسمي يستبعد Tier 5 تلقائياً
    search_res = search_legal_database(db_session, "تنفيذ العقد بحسن النية", country="SA")
    assert search_res.total_results == 1
    assert search_res.results[0].citation.source_tier == 1
    assert search_res.results[0].citation.source_name == "جريدة أم القرى"

    # التحقق من صحة الـ Citations (Citation Verification)
    assert verify_citation_exists(
        db_session, country="SA", official_number="م/191", article_number="94"
    ) is True
    assert verify_citation_exists(
        db_session, country="SA", official_number="999", article_number="1"
    ) is False  # Tier 5 مرفوض في الاستشهاد الرسمي
    assert verify_citation_exists(
        db_session, country="SA", official_number="م/191", article_number="9999"
    ) is False  # مادة مخترعة غير موجودة

