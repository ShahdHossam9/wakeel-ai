"""إدارة الاتصال بقاعدة بيانات القوانين والجلسات (Database Sessions)."""

from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import settings
from backend.app.db.base import Base

# إعداد محرك قاعدة البيانات (يدعم SQLite محلياً وPostgreSQL في الإنتاج)
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    future=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def init_db() -> None:
    """إنشاء جميع جداول قاعدة بيانات القوانين إذا لم تكن موجودة."""
    # استيراد النماذج لضمان تسجيلها في Base.metadata
    from backend.app.models import legal_db  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """توفير جلسة قاعدة بيانات لكل طلب في FastAPI."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

