# Technical Documentation — Milestones 1–4 (Complete Platform)

**Project:** AI Project Intelligence & Risk Advisor  
**Last Updated:** 2026-12-14

---

## 1. Project Overview & Problem Statement

Project managers and software delivery teams track critical delivery signals across scattered documents—project charters (PDF), technical architecture specifications (DOCX), milestone/risk spreadsheets (CSV), and weekly meeting notes (TXT). Manually consolidating these documents slows risk detection, obscures unresolved blockers, and leaves delivery forecasts outdated whenever new meeting notes arrive.

**AI Project Intelligence & Risk Advisor** solves this by uniting a persistent local RAG knowledge base (**Milestone 1**), three specialized extraction and forecasting agents (**Milestone 2**), automated documentation generation, deterministic project health scoring, and a conversational Q&A assistant (**Milestone 3**), culminating in an executive **Project Insights and Risk Summary Dashboard** and **Incremental Document Upload** workflow (**Milestone 4**).

---

## 2. Implemented Features & Supported Workflows

1. **Multi-Format Document Ingestion & Incremental Upload (`src/document_extractor.py`, `src/ingestion_pipeline.py`):**
   - Validates and extracts `PDF` (`pypdf`), `DOCX` (`python-docx`, including tables), `CSV` (row-column preservation), and multi-encoding `TXT` files.
   - Prevents duplicate indexing via SHA-256 content hashes while supporting incremental uploads (new files added alongside prior indexed documents without re-uploading original artifacts).
   - Preserves prior entries by default (`replace_same_filename=False`), with explicit opt-in support for replacing an older same-filename revision after new chunks succeed.
   - Tracks upload, reprocess, duplicate-skip, replacement, deletion, and failure events persistently in SQLite (`ingestion_events`).
2. **RAG Pipeline (`src/text_processor.py`, `src/embedding_service.py`, `src/vector_store.py`, `src/retrieval_service.py`):**
   - Cleans text and splits into overlapping chunks (`CHUNK_SIZE=800`, `CHUNK_OVERLAP=150`).
   - Embeds locally via `fastembed` (`BAAI/bge-small-en-v1.5`, 384-dimensional vectors cached under `data/model_cache/`).
   - Persists chunks in local ChromaDB (`PersistentClient` under `data/vector_store/`) using cosine similarity filtering (`MIN_SIMILARITY_THRESHOLD`).
3. **Milestone 2 Intelligence Agents (`src/agents/`):**
   - **Scope and Deliverable Extraction Agent (`scope_extraction_agent.py`):** Extracts overview, goals, objectives, deliverables, milestones, timelines (preserving ambiguous phrases), ownership (marking missing owners cleanly), and gaps.
   - **Risk Detection and Delivery Forecasting Agent (`risk_detection_agent.py`):** Distinguishes documented vs inferred schedule risks, dependency gaps, and delivery challenges; computes severity via a 3×3 matrix; and classifies delivery outlook (`On Track`, `At Risk`, `Delayed`, `Insufficient Information`) deterministically.
   - **Blocker and Action Item Identification Agent (`blocker_action_agent.py`):** Separates pending vs resolved decisions, captures unresolved blockers, deduplicates cross-document actions (`SequenceMatcher >= 0.82`), and preserves missing owners (`Unassigned`) and dates (`None`).
4. **Documentation Generation & Multi-Format Export (`src/documentation_generation/`):**
   - Generates validated User Stories (`US-001...`), Risk Registers (`RISK-001...`), and Action Item Lists (`ACT-001...`) exportable to Markdown (`.md`), CSV (`.csv`), Word (`.docx`), and multi-page PDF (`.pdf`) saved separately under `data/generated_documents/`.
5. **Deterministic Project Health Scoring (`src/health_scoring/health_calculator.py`):**
   - Evaluates **Overall Project Health (0–100)** deterministically from **Scope Clarity (40%)**, **Timeline Risk (40% via `100 - Timeline Risk`)**, and **Blocker Count (20%)**, with category labels (`Healthy`, `Needs Attention`, `At Risk`, `Critical`, `Insufficient Data`), automatic cache-signature invalidation when documents or outputs change, empty-corpus reset upon deletion, and historical persistence (`health_assessments`).
6. **Conversational Project Intelligence Assistant (`src/conversational_assistant/assistant.py`):**
   - Classifies query intent across 9 classes (covering all 15 standard project status, risk, blocker, deliverable, ownership, missing-info, and health questions), expands follow-ups using conversation history, retrieves directly from live ChromaDB (including newly added incremental docs), verifies every cited `chunk_id`, escapes XML tags against prompt injection, and persists turns in SQLite (`conversation_messages`).
7. **Project Insights and Risk Summary Dashboard (`src/dashboard/milestone3_dashboard.py`):**
   - Connects directly to live ChromaDB, `AgentResultStore`, and `Milestone3Store`.
   - Displays empty state when 0 docs exist, flags stale agents immediately when new incremental uploads await re-analysis, renders health KPIs + dimension progress bars, scope/deliverables/milestone tables, severity bar chart & dependency gaps, pending blockers/decisions/actions tables (including overdue & unassigned counts), and generated documentation summary, plus one-click **"Refresh dashboard intelligence"** and offline **"Recalculate dashboard health"** actions.

---

## 3. Incremental Upload & Rollback Workflow (Milestone 4)

1. User uploads one or more new documents (e.g., new weekly meeting notes or progress tracker) under **Document Upload & Knowledge Base**.
2. `DocumentIngestionPipeline` checks `file_hash` and `get_total_chunk_count()`:
   - Identical content hash skips indexing unless `reprocess=True`.
   - New content when vector store is non-empty sets `is_incremental=True` and leaves all earlier chunks/uploads untouched.
   - Multi-batch `VectorStore.add_chunks` rolls back inserted batch IDs on failure so partial chunks never linger; `reprocess=True` snapshots existing document vectors (`export_document_snapshot`) and restores them (`restore_document_snapshot`) if replacement writes fail.
3. On completion, `app.py` logs an `IngestionEventRecord` in `Milestone3Store`, refreshes health signature checks, clears transient session search caches, and makes the new chunks immediately queryable in RAG Search and the Conversational Assistant while `find_stale_agent_documents` highlights new unanalyzed documents on the Dashboard.

---

## 4. Installation, Environment & Execution Commands

### Prerequisites & Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Environment Variables (Placeholders Only — `.env` is excluded by `.gitignore`)
- `APP_NAME`, `EMBEDDING_MODEL_NAME=BAAI/bge-small-en-v1.5`, `CHUNK_SIZE=800`, `CHUNK_OVERLAP=150`, `DEFAULT_TOP_K=5`, `MIN_SIMILARITY_THRESHOLD=0.35`, `MAX_FILE_SIZE_MB=25`
- `LLM_PROVIDER` (`gemini`, `openai_compatible`, or `ollama`), `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_TIMEOUT_SECONDS=60`
- `AGENT_RETRIEVAL_TOP_K=8`, `AGENT_MIN_SIMILARITY_THRESHOLD=0.20`
- `HEALTH_WEIGHT_SCOPE=0.40`, `HEALTH_WEIGHT_TIMELINE=0.40`, `HEALTH_WEIGHT_BLOCKERS=0.20`, `HEALTH_BLOCKER_PENALTY_PER_ITEM=15.0`
- `HEALTH_THRESHOLD_HEALTHY=80.0`, `HEALTH_THRESHOLD_NEEDS_ATTENTION=60.0`, `HEALTH_THRESHOLD_AT_RISK=40.0`
- `ASSISTANT_MAX_HISTORY_TURNS=6`

### Run Application & Automated Tests
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
.\.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -v
```
Open **http://localhost:8501**.

---

## 5. Known Limitations & Future Improvements

- **Live External/Local LLM Requirement:** Generating new agent findings, generated documents, and LLM conversational answers requires valid API credentials in `.env` (`GEMINI_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`) or a running local `ollama` instance. Deterministic RAG indexing, vector search, SQLite persistence, and Project Health recalculation work offline.
- **File Format Constraints:** Image-only/scanned PDFs (no OCR) and legacy binary `.doc` files are rejected safely with readable messages.
- **No Tracking Workbooks in Workspace:** No Excel tracking workbooks (`.xlsx`) are bundled inside the repository directory; verification matrices and defects are tracked in Markdown reports under `reports/`.
- **Future Enhancements:** Optional OCR ingestion plugin for scanned PDFs, role-based multi-project workspaces in the UI selector, and async task queuing for massive enterprise repositories.
