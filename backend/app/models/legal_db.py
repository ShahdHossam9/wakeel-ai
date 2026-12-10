"""نماذج قاعدة بيانات القوانين والتشريعات والأحكام القضائية (بدون جداول مستخدمين).

تغطي هذه الجداول كافة متطلبات:
- sources.md: Metadata المصدر، مستوى الثقة (source_tier 1-5)، مرجع الجريدة الرسمية (gazette_ref)، وشروط الترخيص.
- technical.md (1.2): تتبع نسخ المواد القانونية وتواريخ السريان (effective_from / effective_to).
- technical.md (2.1): الاحتفاظ بالنص الأصلي للعرض (original_text) والنص المطبّع للبحث (normalized_text).
- technical.md (3.3 & 3.4): التقسيم الهيكلي (باب/فصل/مادة) وتخزين علاقات الإحالة بين المواد (ArticleReference).
"""

from datetime import date, datetime, timezone
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


class LegalDocument(Base):
    """جدول الوثائق القانونية المرجعية (قانون، مرسوم، لائحة، حكم قضائي، مبدأ قضائي، فتوى)."""

    __tablename__ = "legal_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # الدولة ونوع الوثيقة والتصنيف الموضوعي
    country: Mapped[str] = mapped_column(
        String(5), nullable=False, index=True, doc="EG | SA | AE"
    )
    doc_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
        doc="law | decree | regulation | judgment | principle | fatwa",
    )
    law_category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        default="مدني",
        doc="مدني | تجاري | عمالي | جنائي | إجراءات | أحوال شخصية | دستوري | إداري",
    )

    # بيانات التعريف الرسمية
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    official_number: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, doc="رقم القانون أو رقم الطعن/الحكم"
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    court_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True, doc="اسم المحكمة في حال كانت الوثيقة حكماً أو مبدأً قضائياً"
    )

    # بيانات المصدر ومستوى الثقة (من sources.md القسم 4 و 6)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_tier: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        index=True,
        doc="1: الجريدة الرسمية | 2: بوابة تشريعية حكومية | 3: موقع محكمة رسمي | 4: مصدر مرخص | 5: غير رسمي",
    )
    gazette_ref: Mapped[str | None] = mapped_column(
        String(255), nullable=True, doc="رقم العدد وتاريخه في الجريدة الرسمية / الوقائع / أم القرى"
    )

    # تواريخ السريان والحالة القانونية
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="active",
        index=True,
        doc="active (ساري) | amended (معدّل) | repealed (ملغى)",
    )

    # بيانات التوثيق والترخيص
    retrieved_at: Mapped[date] = mapped_column(
        Date, default=lambda: datetime.now(timezone.utc).date(), nullable=False
    )
    license_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # العلاقات
    articles: Mapped[list["LegalArticle"]] = relationship(
        "LegalArticle",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="LegalArticle.id",
    )

    __table_args__ = (
        Index("ix_legal_doc_country_type_year", "country", "doc_type", "year"),
        Index("ix_legal_doc_official_lookup", "country", "official_number", "year"),
    )


class LegalArticle(Base):
    """جدول المواد والفقرات القانونية مع دعم تتبع النسخ والتعديلات الزمنية (Versioning)."""

    __tablename__ = "legal_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("legal_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # التقسيم الهيكلي (قانون <- باب <- فصل <- مادة) - technical.md 3.3
    part_title: Mapped[str | None] = mapped_column(
        String(300), nullable=True, doc="الكتاب أو الباب"
    )
    chapter_title: Mapped[str | None] = mapped_column(
        String(300), nullable=True, doc="الفصل أو الفرع"
    )
    article_number: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True, doc="رقم المادة أو البند (مثال: 147 أو 50 مكرر)"
    )

    # تتبع نسخ المادة وتواريخ سريان كل نسخة - technical.md 1.2
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current_version: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    amendment_note: Mapped[str | None] = mapped_column(
        String(500), nullable=True, doc="بيان القانون المعدِّل وتاريخ التعديل إن وجد"
    )

    # النصوص (الأصلي للعرض والاستشهاد، والمطبّع للبحث) - technical.md 2.1
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False, index=False)
    legal_principle: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="ملخص المبدأ القانوني المستخلص من المادة أو الحكم"
    )

    # حقول البحث الدلالي والهجين
    keywords_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # العلاقات
    document: Mapped["LegalDocument"] = relationship("LegalDocument", back_populates="articles")
    outgoing_references: Mapped[list["ArticleReference"]] = relationship(
        "ArticleReference",
        foreign_keys="ArticleReference.source_article_id",
        back_populates="source_article",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index(
            "ix_article_doc_num_current",
            "document_id",
            "article_number",
            "is_current_version",
        ),
    )


class ArticleReference(Base):
    """جدول الإحالات بين المواد القانونية (technical.md 3.4).

    يسمح باسترجاع المادة المحال إليها تلقائياً (مثلاً: 'مع عدم الإخلال بأحكام المادة 50').
    """

    __tablename__ = "article_references"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("legal_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_article_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("legal_articles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_article_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    target_article_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("legal_articles.id", ondelete="SET NULL"), nullable=True
    )
    reference_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="cross_reference",
        doc="cross_reference | exception | amendment",
    )

    source_article: Mapped["LegalArticle"] = relationship(
        "LegalArticle",
        foreign_keys=[source_article_id],
        back_populates="outgoing_references",
    )

