"""نقطة تشغيل تطبيق FastAPI الرئيسي لنظام Wakeel AI."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes import (
    analysis,
    drafting,
    knowledge_base,
    search,
    summarization,
)
from backend.app.config import settings
from backend.app.db.session import init_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """تهيئة جداول قاعدة بيانات القوانين عند بدء التشغيل."""
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "وكيل قانوني ذكي يعتمد على الذكاء الاصطناعي – قاعدة بيانات القوانين والتشريعات والأحكام "
        "مع محرك Corrective RAG (CRAG)، صياغة المستندات، تحليل العقود، وتلخيص الأحكام."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(knowledge_base.router, prefix=settings.api_v1_prefix)
app.include_router(search.router, prefix=settings.api_v1_prefix)
app.include_router(summarization.router, prefix=settings.api_v1_prefix)
app.include_router(analysis.router, prefix=settings.api_v1_prefix)
app.include_router(drafting.router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    """فحص جاهزية الخادم وقاعدة بيانات القوانين."""
    return {
        "status": "ok",
        "app": settings.app_name,
        "disclaimer": settings.legal_disclaimer,
    }
