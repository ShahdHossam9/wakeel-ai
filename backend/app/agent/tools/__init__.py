"""أدوات الوكيل القانوني الذكي (Wakeel AI Agent Tools)."""

from backend.app.agent.tools.case_summarizer import (
    CaseSummaryResult,
    summarize_legal_case,
)
from backend.app.agent.tools.document_analyzer import (
    DetectedLegalRisk,
    DocumentAnalysisResult,
    ExtractedClauseItem,
    analyze_legal_document,
)
from backend.app.agent.tools.document_drafter import (
    DraftedDocumentResult,
    draft_legal_document,
    export_rtl_document,
    load_legal_templates,
)
from backend.app.agent.tools.legal_search import (
    LegalSearchToolOutput,
    execute_legal_search_tool,
    format_retrieved_sources_for_prompt,
)

__all__ = [
    "LegalSearchToolOutput",
    "execute_legal_search_tool",
    "format_retrieved_sources_for_prompt",
    "CaseSummaryResult",
    "summarize_legal_case",
    "ExtractedClauseItem",
    "DetectedLegalRisk",
    "DocumentAnalysisResult",
    "analyze_legal_document",
    "DraftedDocumentResult",
    "draft_legal_document",
    "export_rtl_document",
    "load_legal_templates",
]
