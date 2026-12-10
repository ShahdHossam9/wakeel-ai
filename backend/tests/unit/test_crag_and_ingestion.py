"""اختبارات الوحدة لخط الإدخال الهيكلي (Ingestion Pipeline) ونظام الاسترجاع التصحيحي (Corrective RAG - CRAG)."""

from datetime import date
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.ingestion.pipeline import ingest_raw_law_text
from backend.app.ingestion.versioning import (
    apply_legislative_amendment,
    get_article_version_history,
)
from backend.app.rag.chunking import chunk_legal_document_text
from backend.app.rag.crag import (
    CRAGState,
    rewrite_colloquial_to_legal,
    run_corrective_rag,
)


RAW_CIVIL_LAW_SAMPLE = """
الوقائع المصرية - العدد 108 مكرر
- 15 -

الباب الأول: الالتزامات بوجه عام
الفصل الأول: العقد

مادة (147):
1- العقد شريعة المتعاقدين، فلا يجوز نقضه ولا تعديله إلا باتفاق الطرفين، أو للأسباب التي يقررها القانون.
2- ومع ذلك إذا طرأت حوادث استثنائية عامة لم يكن في الوسع توقعها وترتب على حدوثها أن تنفيذ الالتزام التعاقدي صار مرهقاً للمدين بحيث يهدده بخسارة فادحة، جاز للقاضي تبعاً للظروف وبعد الموازنة بين مصلحة الطرفين أن يرد الالتزام المرهق إلى الحد المعقول.

مادة (148):
يجب تنفيذ العقد طبقاً لما اشتمل عليه وبطريقة تتفق مع ما يوجبه حسن النية، ومع عدم الإخلال بأحكام المادة (147) من هذا القانون.

مادة (157):
في العقود الملزمة للجانبين، إذا لم يوف أحد المتعاقدين بالتزامه جاز للمتعاقد الآخر بعد إعذاره المدين أن يطالب بتنفيذ العقد أو بفسخه، مع التعويض في الحالتين إن كان له مقتض.

الباب الثاني: آثار الالتزام
الفصل الثاني: التنفيذ بطريق التعويض

مادة (224):
1- لا يكون التعويض الاتفاقي مستحقاً إذا أثبت المدين أن الدائن لم يلحقه أي ضرر.
2- ويجوز للقاضي أن يخفض هذا التعويض إذا أثبت المدين أن التقدير كان مبالغاً فيه إلى درجة كبيرة، أو أن الالتزام الأصلي قد نفذ في جزء منه.
"""


@pytest.fixture()
def seeded_db() -> Session:
    """إنشاء قاعدة بيانات قوانين في الذاكرة وتغذيتها عبر الـ Ingestion Pipeline."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, class_=Session)
    session = TestingSession()

    ingest_raw_law_text(
        session,
        country="EG",
        doc_type="law",
        law_category="مدني",
        title="القانون المدني المصري",
        official_number="131",
        year=1948,
        source_name="الوقائع المصرية (الجريدة الرسمية)",
        source_url="https://elpai.idsc.gov.eg",
        source_tier=1,
        raw_text=RAW_CIVIL_LAW_SAMPLE,
        gazette_ref="العدد 108 مكرر",
        effective_from=date(1949, 10, 15),
    )
    try:
        yield session
    finally:
        session.close()


def test_structural_legal_chunker() -> None:
    """اختبار التقسيم الهيكلي للنص القانوني (قانون <- باب <- فصل <- مادة) واستخراج الإحالات."""
    chunks = chunk_legal_document_text(RAW_CIVIL_LAW_SAMPLE)
    assert len(chunks) == 4
    assert chunks[0].article_number == "147"
    assert chunks[0].part_title == "الباب الأول: الالتزامات بوجه عام"
    assert chunks[0].chapter_title == "الفصل الأول: العقد"
    assert chunks[1].article_number == "148"
    assert chunks[1].referenced_articles == ["147"]
    assert chunks[3].article_number == "224"
    assert chunks[3].part_title == "الباب الثاني: آثار الالتزام"


def test_legislative_version_history(seeded_db: Session) -> None:
    """اختبار تتبع سجل التعديلات التشريعية للمادة الواحدة عبر الزمن."""
    apply_legislative_amendment(
        seeded_db,
        document_id=1,
        article_number="157",
        new_text="النص المعدل للمادة 157 بعد إضافة شرط الإخطار الإلكتروني الرسمي.",
        effective_from=date(2025, 1, 1),
        amendment_law_ref="معدلة بالقانون رقم 10 لسنة 2025",
    )
    history = get_article_version_history(seeded_db, document_id=1, article_number="157")
    assert len(history) == 2
    assert history[0].version_number == 1
    assert history[0].is_current_version is False
    assert history[0].effective_to == date(2025, 1, 1)
    assert history[1].version_number == 2
    assert history[1].is_current_version is True


def test_crag_correct_path_and_colloquial_rewriting(seeded_db: Session) -> None:
    """اختبار مسار CRAG الصحيح (CORRECT) مع تحويل العامية إلى فصحى قانونية وتنقيح الفقرات."""
    colloquial_query = "الشرط الجزائي في العقد مبالغ فيه أوي، هل ينفع القاضي يخفض التعويض؟"
    rewritten = rewrite_colloquial_to_legal(colloquial_query)
    assert "تخفيض الشرط الجزائي" in rewritten

    crag_res = run_corrective_rag(seeded_db, colloquial_query, country="EG")
    assert crag_res.can_answer is True
    assert crag_res.final_state == CRAGState.CORRECT
    assert len(crag_res.results) >= 1
    assert crag_res.results[0].citation.article_number == "224"
    assert len(crag_res.refined_knowledge[0].refined_clauses) >= 1


def test_crag_corrective_recovery_when_initial_filter_fails(seeded_db: Session) -> None:
    """اختبار المسار التصحيحي في CRAG: عندما يفشل الاسترجاع الأولي بسبب فلتر ضيق، يتدخل المسار التصحيحي ويسترجع المادة الصحيحة."""
    # المستخدم سأل عن الظروف الطارئة لكن حدد خطأً law_category='عمالي' بينما المادة في 'مدني'
    query = "حصلت ظروف قهرية وغلاء أسعار خلاني مش قادر أنفذ العقد وهخسر خسارة فادحة"
    crag_res = run_corrective_rag(
        seeded_db,
        query,
        country="EG",
        law_category="عمالي",
    )
    # الاسترجاع الأولي كان INCORRECT بسبب الفلتر الخاطئ، ثم تدخل المسار التصحيحي وصحح النتيجة إلى CORRECT!
    assert crag_res.initial_state == CRAGState.INCORRECT
    assert crag_res.final_state == CRAGState.CORRECT
    assert crag_res.corrective_action_taken == "corrective_query_decomposition_and_broadened_retrieval"
    assert crag_res.can_answer is True
    assert crag_res.results[0].citation.article_number == "147"


def test_crag_incorrect_safe_legal_abstention(seeded_db: Session) -> None:
    """اختبار امتناع CRAG الآمن عن الهلوسة (Safe Legal Abstention) عندما لا يوجد مصدر في قاعدة المعرفة."""
    unanswerable_query = "ما هي رسوم تسجيل المركبات الفضائية السياحية في المدار الأرضي؟"
    crag_res = run_corrective_rag(seeded_db, unanswerable_query, country="EG")

    assert crag_res.final_state == CRAGState.INCORRECT
    assert crag_res.can_answer is False
    assert crag_res.abstention_reason is not None
    assert "No Hallucination" in crag_res.abstention_reason
    assert crag_res.results == []

