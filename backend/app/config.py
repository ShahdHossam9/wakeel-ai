"""إعدادات النظام والمتغيرات البيئية لمشروع Wakeel AI."""

import os
from dataclasses import dataclass, field


LEGAL_DISCLAIMER_AR = (
    "تنبيه مهني: هذه المخرجات مسودة استرشادية مولّدة بواسطة وكيل الذكاء الاصطناعي (Wakeel AI) "
    "تحت إشراف المحامي، ولا تُعد استشارة قانونية نهائية أو بديلاً عن المراجعة المهنية للمحامي المرخص."
)


@dataclass
class Settings:
    """إعدادات التطبيق الأساسية مع قيم افتراضية آمنة للتطوير المحلي."""

    app_name: str = field(default_factory=lambda: os.getenv("APP_NAME", "Wakeel AI"))
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    debug: bool = field(
        default_factory=lambda: os.getenv("DEBUG", "true").lower() in ("1", "true", "yes")
    )
    api_v1_prefix: str = field(default_factory=lambda: os.getenv("API_V1_PREFIX", "/api/v1"))

    # إعدادات الأمان والمصادقة
    secret_key: str = field(
        default_factory=lambda: os.getenv(
            "SECRET_KEY", "wakeel-ai-dev-secret-key-change-in-production-2026"
        )
    )
    algorithm: str = field(default_factory=lambda: os.getenv("ALGORITHM", "HS256"))
    access_token_expire_minutes: int = field(
        default_factory=lambda: int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))
    )

    # إعدادات قاعدة البيانات (SQLite افتراضياً للتطوير السريع، PostgreSQL للإنتاج)
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./wakeel_dev.db")
    )

    # إعدادات نماذج الذكاء الاصطناعي (Claude API)
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    llm_primary_model: str = field(
        default_factory=lambda: os.getenv("LLM_PRIMARY_MODEL", "claude-3-5-sonnet-latest")
    )
    llm_fast_model: str = field(
        default_factory=lambda: os.getenv("LLM_FAST_MODEL", "claude-3-5-haiku-latest")
    )
    llm_max_steps: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_STEPS", "6")))

    # إعدادات البحث القانوني والـ Guardrails
    default_country: str = field(default_factory=lambda: os.getenv("DEFAULT_COUNTRY", "EG"))
    min_citation_confidence: float = field(
        default_factory=lambda: float(os.getenv("MIN_CITATION_CONFIDENCE", "0.65"))
    )
    enable_pii_masking: bool = field(
        default_factory=lambda: os.getenv("ENABLE_PII_MASKING", "true").lower()
        in ("1", "true", "yes")
    )
    legal_disclaimer: str = LEGAL_DISCLAIMER_AR


settings = Settings()

