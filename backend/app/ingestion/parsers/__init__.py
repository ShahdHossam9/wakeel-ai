"""محللات المستندات القانونية وتقييم جودة الـ OCR (Document Parsers & OCR Confidence)."""

from backend.app.ingestion.parsers.document_parser import (
    ParsedDocument,
    ParsedSegment,
    evaluate_ocr_confidence,
    parse_legal_document_content,
)

__all__ = [
    "ParsedDocument",
    "ParsedSegment",
    "evaluate_ocr_confidence",
    "parse_legal_document_content",
]

