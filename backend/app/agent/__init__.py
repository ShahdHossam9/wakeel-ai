"""حزمة الوكيل القانوني الذكي (Wakeel AI Agent Package)."""

from backend.app.agent.guardrails import (
    CitationVerificationResult,
    detect_prompt_injection,
    mask_pii_text,
    verify_generated_citations,
    wrap_untrusted_document,
)
from backend.app.agent.orchestrator import (
    AgentOrchestrator,
    AgentResponse,
    AgentStepTrace,
    LLMClient,
)

__all__ = [
    "AgentOrchestrator",
    "AgentResponse",
    "AgentStepTrace",
    "LLMClient",
    "CitationVerificationResult",
    "detect_prompt_injection",
    "mask_pii_text",
    "verify_generated_citations",
    "wrap_untrusted_document",
]

