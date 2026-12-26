# Wakeel AI — Arabic Legal AI Assistant (Corrective RAG & Citation Verification)

**Wakeel AI** is an AI-powered Arabic legal assistant built with **FastAPI**, **PostgreSQL (`pgvector`)**, and **Corrective RAG (CRAG)** for law firms and legal practitioners across the Arab world (starting with **Egypt (`EG`)**, **Saudi Arabia (`SA`)**, and the **UAE (`AE`)**). It accelerates legal research, contract drafting, document risk analysis, and case summarization under lawyer supervision—with strict source grounding, citation verification, and safe abstention when evidence is insufficient.

---

## Key Features

1. **Corrective & Hybrid Legal Search (`GET /api/v1/search` & `POST /api/v1/search/ask`):**
   - Normalizes and rewrites colloquial Arabic legal questions into formal statutory queries (`backend/app/utils/arabic.py`).
   - Runs hybrid retrieval + reranking (`backend/app/rag/retriever.py`, `reranker.py`) and grades retrieved confidence via **Corrective RAG** (`backend/app/rag/crag.py`).
   - Enforces fail-safe abstention (`has_sufficient_sources: false`) when legal backing falls below `MIN_CITATION_CONFIDENCE`.
2. **Agent Orchestrator, Guardrails & Citation Verification (`backend/app/agent/`):**
   - Screens inputs for prompt injection (`prompt_injection_detected`) and applies deterministic legal guardrails (`guardrails.py`).
   - Verifies every cited article number against retrieved statutes (`citations_verified`, `verified_articles`, `hallucinated_articles`) and returns structured execution traces (`trace_steps`).
3. **Template-Grounded Document Drafting (`POST /api/v1/drafting`):**
   - Generates formal Arabic legal memos, contracts, and legal notices grounded in verified templates (`data/templates/legal_templates.json` & `/api/v1/drafting/templates`).
4. **Contract & Document Analysis (`POST /api/v1/analysis`):**
   - Extracts key contractual clauses, legal risks, and penalty conditions linked directly to their original sections.
5. **Case & Judgment Summarization (`POST /api/v1/summarization`):**
   - Produces structured judicial summaries covering Facts, Defenses, Court Reasoning, Verdict, and Legal Principles.
6. **Versioned Knowledge Base & Multi-Tenancy (`POST/GET /api/v1/knowledge-base`):**
   - Tracks legislative amendments using `effective_from` / `effective_to` and supports point-in-time queries via `as_of_date`, with tenant isolation (`tenant_id`).

---

## Bilingual Usage & Arabic Legal Example

**Sample Arabic Legal Query (`POST /api/v1/search/ask`):**

```json
{
  "query": "لو حصلت ظروف استثنائية بعد توقيع العقد وخلت التنفيذ مرهق جداً للمدين، هل ينفع القاضي يعدل الالتزام؟",
  "country": "EG",
  "law_category": "مدني",
  "top_k": 5
}
```

**What the Pipeline Performs:**
1. **Arabic Query Normalization & Rewriting:** Maps the colloquial query (`ظروف استثنائية`, `التنفيذ مرهق`) to formal legal concepts (`القوة الملزمة للعقد ونظرية الظروف الطارئة`).
2. **Temporal & Jurisdictional Retrieval:** Retrieves **Egyptian Civil Code (Law No. 131 of 1948), Article 147** (`القانون المدني المصري - المادة 147`) and checks `effective_from` / `source_tier`.
3. **CRAG & Citation Guardrails:** Verifies that cited article numbers (`["147"]`) appear in retrieved statutes (`hallucinated_articles: []`) and attaches official gazette metadata (`الوقائع المصرية`).

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service readiness check & legal disclaimer |
| `GET` | `/api/v1/search` | Corrective RAG (CRAG) legal search with `as_of_date` & jurisdiction filters |
| `POST` | `/api/v1/search/ask` | Agent Orchestrator with guardrails, citation verification & trace steps |
| `POST` / `GET` | `/api/v1/knowledge-base/*` | Ingest & query versioned statutes, decrees, and court judgments |
| `POST` | `/api/v1/analysis` | Extract clauses, risks, and obligations from legal documents |
| `GET` / `POST` | `/api/v1/drafting/*` | List approved legal templates and generate grounded legal drafts |
| `POST` | `/api/v1/summarization` | Summarize court rulings into structured legal sections |

Interactive API docs are available at `/docs` (Swagger UI) and `/redoc` once running.

---

## Project Structure

```text
wakeel-ai/
├── backend/
│   ├── app/
│   │   ├── agent/          # AgentOrchestrator, guardrails, prompts & tools
│   │   ├── api/routes/     # FastAPI endpoints (search, knowledge_base, analysis, drafting, summarization)
│   │   ├── db/             # SQLAlchemy session & database setup (SQLite dev / PostgreSQL + pgvector)
│   │   ├── ingestion/      # Document parsing & legal metadata ingestion
│   │   ├── models/         # ORM models with temporal versioning & tenant isolation
│   │   ├── rag/            # Chunking, embeddings, hybrid retriever, reranker & Corrective RAG (crag.py)
│   │   ├── schemas/        # Pydantic v2 request/response contracts
│   │   ├── services/       # Drafting, analysis & summarization domain services
│   │   ├── utils/arabic.py # Arabic text normalization & diacritic/letter helpers
│   │   ├── config.py       # Pydantic Settings configuration
│   │   └── main.py         # FastAPI application entrypoint
│   └── tests/              # Unit & evaluation tests (pytest)
├── data/
│   ├── raw/                # Initial seeded Egyptian/Arab legal corpora (initial_laws.json)
│   └── templates/          # Approved legal drafting templates (legal_templates.json)
├── infra/                  # Backend Dockerfile
├── scripts/                # Knowledge base seeding script (seed_laws.py)
├── docker-compose.yml      # PostgreSQL (pgvector:pg16), Redis 7 & FastAPI backend
├── pyproject.toml          # Dependencies & pytest config
└── .env.example            # Environment variable template
```

---

## Quick Start

### Option 1: Local Development (SQLite)

```bash
# 1. Install package with dev dependencies
pip install -e ".[dev]"

# 2. Configure environment
cp .env.example .env

# 3. Seed initial legal corpus (optional)
python scripts/seed_laws.py

# 4. Start FastAPI server
uvicorn backend.app.main:app --reload --port 8000

# 5. Run unit & evaluation tests
pytest
```

### Option 2: Docker Compose (PostgreSQL + `pgvector` + Redis)

```bash
cp .env.example .env
docker compose up --build
```

---

## Reference Documentation

- [business.md](business.md): Product vision, market gap, target audience, and business model.
- [requirements.md](requirements.md): Functional/non-functional requirements and system architecture.
- [technical.md](technical.md): Engineering design for hallucination mitigation, Arabic NLP normalization, and multi-tenancy.
- [sources.md](sources.md): Legal source metadata schema and source trust tiers (`source_tier` 1–5).

> **Professional Disclaimer:** All Wakeel AI outputs are preliminary assistive drafts designed to support licensed legal professionals and do not replace formal human legal review.
