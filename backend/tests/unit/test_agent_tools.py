"""اختبارات الوحدة لأدوات التلخيص (Feature 4)، تحليل العقود والـ OCR (Feature 3)، وصياغة المستندات (Feature 2)."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.agent.tools.case_summarizer import summarize_legal_case
from backend.app.agent.tools.document_analyzer import analyze_legal_document
from backend.app.agent.tools.document_drafter import draft_legal_document
from backend.app.db.base import Base
from backend.app.ingestion.parsers.document_parser import evaluate_ocr_confidence
from backend.app.services.knowledge_base_service import ingest_legal_document
from scripts.seed_laws import SEED_DOCUMENTS


@pytest.fixture()
def tools_db() -> Session:
    """تجهيز قاعدة بيانات القوانين للاختبار."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, class_=Session)
    session = TestingSession()

    for doc_payload in SEED_DOCUMENTS:
        ingest_legal_document(session, doc_payload)

    try:
        yield session
    finally:
        session.close()


def test_case_summarizer_levels_and_map_reduce(tools_db: Session) -> None:
    """اختبار تلخيص حكم قضائي بمستوياته الثلاثة واستخراج الوقائع والدفوع والأسباب والمنطوق والمبدأ."""
    sample_judgment = """
    تتحصل الوقائع في أن المدعي أقام الدعوى بموجب عقد توريد مؤرخ 2023/01/15 يطالب فيه بفسخ العقد والتعويض.
    وتمسك المدعى عليه بالدفع بعدم قبول الدعوى لعدم سبقها بإعذار رسمي، كما دفع بأن الشرط الجزائي مبالغ فيه إلى درجة كبيرة.
    وحيث إن المقرر في قضاء محكمة النقض أن وجود الشرط الجزائي يفترض معه تحقق الضرر إلا أنه يجوز للمدين إثبات المبالغة في التقدير.
    وحيث إن المحكمة استندت إلى أن المدين قد نفذ جزءاً كبيراً من التزاماته التعاقدية بحسن نية.
    فلهذه الأسباب حكمت المحكمة بقبول الطعن شكلاً وتخفيض التعويض الاتفاقي إلى الحد المعقول.
    """

    detailed = summarize_legal_case(
        tools_db, sample_judgment, summary_level="detailed", country="EG"
    )
    assert len(detailed.facts) >= 1
    assert len(detailed.defenses) >= 1
    assert len(detailed.reasoning) >= 1
    assert "حكمت المحكمة" in detailed.ruling
    assert "المقرر في قضاء محكمة النقض" in detailed.extracted_legal_principle
    assert len(detailed.supporting_citations) >= 1

    one_line = summarize_legal_case(
        tools_db, sample_judgment, summary_level="one_line", country="EG"
    )
    assert "النزاع:" in one_line.summary_text and "المنطوق:" in one_line.summary_text

    # اختبار Map-Reduce على نص طويل
    long_judgment = (sample_judgment.strip() + "\n") * 8
    long_res = summarize_legal_case(
        tools_db,
        long_judgment,
        summary_level="paragraph",
        country="EG",
        max_chunk_chars=500,
    )
    assert long_res.chunks_processed >= 2


def test_document_analyzer_risks_and_ocr_confidence(tools_db: Session) -> None:
    """اختبار تحليل عقد واستخراج المخاطر مع ربطها برقم البند/الصفحة والسند القانوني من CRAG."""
    sample_contract = """
    البند (1): تم هذا العقد في تاريخ 2026-05-01 بين الطرف الأول شركة الأمل والطرف الثاني مكتب النور.
    البند (2): يلتزم الطرف الثاني بتوريد المعدات المتفق عليها خلال ثلاثين يوماً.
    البند (3): يحق للطرف الأول وحده تعديل الأسعار والشروط بالإرادة المنفردة دون موافقة الطرف الثاني.
    البند (4): في حال التأخير يطبق شرط جزائي بمبلغ مليون جنيه نهائي وبات غير قابل للتخفيض ولا يخضع لرقابة القضاء.
    البند (5): يعتبر العقد مفسوخاً من تلقاء نفسه دون حاجة إلى إنذار أو إعذار رسمي.
    """

    analysis = analyze_legal_document(tools_db, sample_contract, country="EG")
    assert analysis.ocr_confidence >= 0.90
    assert analysis.is_low_ocr_confidence is False
    assert "2026-05-01" in analysis.dates
    assert len(analysis.obligations) >= 1
    assert len(analysis.penalty_clauses) >= 1
    assert len(analysis.termination_clauses) >= 1
    assert len(analysis.risks) == 3

    # التأكد من أن كل مخاطرة مربوطة برقم البند والصفحة وبسند قانوني موثق من CRAG
    high_risks = [r for r in analysis.risks if r.severity == "high"]
    assert len(high_risks) == 2
    penalty_risk = next(r for r in high_risks if "شرط جزائي" in r.title)
    assert "البند (4) - صفحة 1" in penalty_risk.location_ref
    assert penalty_risk.governing_citation is not None
    assert penalty_risk.governing_citation.article_number == "224"

    # اختبار كشف نص OCR منخفض الجودة
    garbled_ocr = "ا ل م ا د ة ~^`¤¦§¨©«¬®¯ ب ن د غ ي ر و ا ض ح ~^`¤¦§"
    conf, is_low, warn = evaluate_ocr_confidence(garbled_ocr)
    assert is_low is True
    assert conf < 0.70
    assert warn is not None


def test_document_drafter_and_rtl_export(tools_db: Session) -> None:
    """اختبار صياغة مسودة عقد ومذكرة مع التعديل التفاعلي والتحقق من المراجع وتصدير Word RTL."""
    draft = draft_legal_document(
        tools_db,
        template_type="legal_notice",
        country="EG",
        first_party="شركة البناء الحديثة",
        second_party="مؤسسة التوريدات الهندسية",
        subject_and_facts="تأخر المنذر إليه في تنفيذ التزامه بتسليم الدفعة الثانية من الخامات رغم حلول الأجل.",
        requests_or_terms="التنبيه رسمياً بضرورة التنفيذ خلال 15 يوماً وإلا سيتم فسخ العقد والمطالبة بالتعويض.",
        modification_instruction="خلي الصياغة أقوى وضيف بند للتعويض",
        export_format="word_doc_rtl",
    )

    assert draft.citation_verification is not None
    assert draft.citation_verification.is_valid is True
    assert len(draft.citations) >= 1
    assert "ننبه تنبيهاً قاطعاً وحاسماً" in draft.draft_markdown
    assert "بند إضافي (بناءً على طلب التعديل): التعويض وجبر الضرر" in draft.draft_markdown
    assert 'dir="rtl"' in draft.exported_content
    assert draft.export_filename.endswith(".doc")

