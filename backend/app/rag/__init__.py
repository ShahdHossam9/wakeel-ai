"""حزمة الاسترجاع القانوني التصحيحي (Corrective RAG - CRAG)."""

from backend.app.rag.chunking import LegalStructuredChunk, chunk_legal_document_text
from backend.app.rag.crag import (
    CRAGPipelineResult,
    RefinedLegalStrip,
    refine_article_knowledge,
    rewrite_colloquial_to_legal,
    run_corrective_rag,
)
from backend.app.rag.embeddings import compute_text_embedding, cosine_similarity
from backend.app.rag.reranker import (
    CRAGEvaluationReport,
    CRAGState,
    ChunkGrade,
    evaluate_and_rerank_candidates,
)
from backend.app.rag.retriever import retrieve_hybrid_candidates

__all__ = [
    "LegalStructuredChunk",
    "chunk_legal_document_text",
    "compute_text_embedding",
    "cosine_similarity",
    "retrieve_hybrid_candidates",
    "CRAGState",
    "ChunkGrade",
    "CRAGEvaluationReport",
    "evaluate_and_rerank_candidates",
    "CRAGPipelineResult",
    "RefinedLegalStrip",
    "rewrite_colloquial_to_legal",
    "refine_article_knowledge",
    "run_corrective_rag",
]

