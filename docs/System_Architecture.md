# System Architecture — AI Project Intelligence & Risk Advisor

This document describes the complete unified system architecture spanning **Milestone 1** (Document Ingestion & RAG Foundation), **Milestone 2** (Project Intelligence Agents), **Milestone 3** (Documentation Generation, Project Health Scoring, Conversational Assistant), and **Milestone 4** (Incremental Document Upload & Executive Project Insights and Risk Summary Dashboard).

## Architecture Diagram

```mermaid
flowchart TD
    UI["Unified 6-Tab Streamlit UI (app.py + src/agent_dashboard.py + src/dashboard/milestone3_dashboard.py)"]
    Upload["Upload & Validation (src/document_extractor.py)"]
    Chunk["Cleaning & Chunking (src/text_processor.py)"]
    Embed["Local Embedding Model (src/embedding_service.py: FastEmbed BAAI/bge-small-en-v1.5)"]
    VectorDB[("ChromaDB Persistent Vector Store (data/vector_store/)")]
    Uploads[("Saved Source Copies (data/uploads/)")]
    RAG["Shared Retrieval Service (src/retrieval_service.py)"]
    BaseAgent["RAG Evidence & Grounding Layer (src/agents/base_agent.py)"]
    ScopeAgent["Scope & Deliverable Agent (src/agents/scope_extraction_agent.py)"]
    RiskAgent["Risk & Forecasting Agent (src/agents/risk_detection_agent.py)"]
    BlockerAgent["Blocker & Action Agent (src/agents/blocker_action_agent.py)"]
    DocGen["Documentation Generation & Export (src/documentation_generation/)"]
    Health["Deterministic Health Scoring (src/health_scoring/health_calculator.py)"]
    Assistant["Conversational RAG Assistant (src/conversational_assistant/assistant.py)"]
    LLM["Structured LLM Client (src/llm_client.py: Gemini / OpenAI-compatible / Ollama)"]
    Schemas["Pydantic v2 Schemas & Grounding Validators (src/agent_models.py + src/milestone3_models.py)"]
    IntelDB[("SQLite Intelligence Store (data/agent_results.db)")]
    GenExports[("Exported Reports (data/generated_documents/)")]

    UI --> Upload
    Upload --> Chunk
    Upload --> Uploads
    Chunk --> Embed
    Embed --> VectorDB
    UI --> RAG
    RAG --> Embed
    RAG --> VectorDB
    UI --> ScopeAgent
    UI --> RiskAgent
    UI --> BlockerAgent
    UI --> DocGen
    UI --> Health
    UI --> Assistant
    ScopeAgent --> BaseAgent
    RiskAgent --> BaseAgent
    BlockerAgent --> BaseAgent
    DocGen --> BaseAgent
    Assistant --> BaseAgent
    BaseAgent --> RAG
    ScopeAgent --> LLM
    RiskAgent --> LLM
    BlockerAgent --> LLM
    DocGen --> LLM
    Assistant --> LLM
    LLM --> Schemas
    BaseAgent --> Schemas
    Schemas --> IntelDB
    Health --> IntelDB
    DocGen --> GenExports
    IntelDB --> Health
    IntelDB --> Assistant
    IntelDB --> UI
```

## Milestone 1 Architecture (Reused Foundation)

1. **Document Ingestion & Validation (`src/document_extractor.py`, `src/ingestion_pipeline.py`):**
   - Validates extension, size limits, and file signatures (`%PDF-`, DOCX ZIP structure, non-binary text decoding).
   - Computes SHA-256 `file_hash` to skip duplicate indexing unless reprocessing is requested.
   - Extracts location-tagged `ExtractedSection` blocks (`Page N`, DOCX headings/tables, CSV row batches, TXT full text).
2. **Cleaning, Chunking, Embedding, and Storage (`src/text_processor.py`, `src/embedding_service.py`, `src/vector_store.py`):**
   - Cleans control characters/whitespace and builds overlapping `DocumentChunk` records (`chunk_size=800`, `chunk_overlap=150`).
   - Embeds chunks locally using `BAAI/bge-small-en-v1.5` (384 dimensions via ONNX Runtime) cached in `data/model_cache/`.
   - Persists chunks, vectors, and metadata in ChromaDB under `data/vector_store/` (`hnsw:space = "cosine"`).
3. **Shared Retrieval (`src/retrieval_service.py`):**
   - Embeds queries with the same model, searches ChromaDB, calculates `similarity_score = 1.0 - cosine_distance`, and enforces `min_similarity_threshold`.

## Milestone 2 Additions

1. **Agent Evidence Layer (`src/agents/base_agent.py`):**
   - Executes curated domain queries through Milestone 1 `RetrievalService`, enforces cross-document coverage across unrepresented documents, deduplicates by `chunk_id`, and builds `<retrieved_evidence_chunk>` XML blocks escaped against prompt injection.
2. **Three Specialized Agents (`src/agents/`):**
   - **Scope & Deliverable Extraction Agent:** Extracts goals, secondary objectives, deliverables, milestones, timelines, responsibilities, and missing scope info.
   - **Risk Detection & Delivery Forecasting Agent:** Extracts documented and inferred schedule risks, dependency gaps, and delivery challenges; computes severity via a 3x3 risk matrix; and assigns delivery outlook (`On Track`, `At Risk`, `Delayed`, `Insufficient Information`) via deterministic rules.
   - **Blocker & Action Item Identification Agent:** Separates resolved vs pending decisions, identifies unresolved blockers, extracts action items while preserving missing owners/due dates, and deduplicates overlapping actions across documents.
3. **LLM Transport Abstraction (`src/llm_client.py`):**
   - Connects over HTTP (`httpx`) to Gemini, OpenAI-compatible APIs, or local Ollama without coupling agent logic to one vendor.
4. **Validation & Persistent Storage (`src/agent_models.py`, `src/agent_store.py`):**
   - Validates generated JSON against Pydantic v2 models and verifies all `SourceReference` entries against actual retrieved chunks.
   - Persists runs and document-run relationships in SQLite (`data/agent_results.db`), surviving application restarts.

## Milestone 3 Final Integration Additions

1. **Documentation Generation & Multi-Format Export (`src/documentation_generation/`):**
   - `doc_generator.py` synthesizes User Stories (`US-001...`), Risk Registers (`RISK-001...`), and Structured Action Item Lists (`ACT-001...`) grounded in ChromaDB evidence + Milestone 2 findings.
   - `doc_exporter.py` generates Markdown, CSV, DOCX, and multi-page PDF artifacts stored separately under `data/generated_documents/`.
2. **Deterministic Project Health Scoring (`src/health_scoring/health_calculator.py`):**
   - Computes Scope Clarity (`40%`), Timeline Risk (`40%`), and Blocker Count (`20%`) deterministically from persisted Milestone 2 outputs without LLM guessing, tracking historical assessments in SQLite whenever document hashes or agent outputs change.
3. **Conversational Project Intelligence Assistant (`src/conversational_assistant/assistant.py`):**
   - Integrates question intent classification, multi-turn history expansion, RAG retrieval, Milestone 2/3 intelligence summaries, anti-fabrication citation checks, and SQLite conversation history persistence.
4. **Unified 6-Tab Executive Experience (`src/dashboard/milestone3_dashboard.py`, `app.py`):**
   - Organizes all Milestone 1, 2, 3, and 4 modules plus the consolidated **Project Insights Dashboard** inside a clean six-tab Streamlit interface backed by unified SQLite persistence (`Milestone3Store`, `AgentResultStore`) and ChromaDB (`VectorStore`).

## Milestone 4 Incremental Upload & Dashboard Sync Additions

1. **Incremental Knowledge-Base Ingestion & Recovery (`src/ingestion_pipeline.py`, `src/vector_store.py`, `src/milestone3_store.py`):**
   - Detects existing corpus size (`get_total_chunk_count() > 0`) to classify new arrivals (`is_incremental=True`) while keeping existing chunks and uploads untouched.
   - Protects reprocess and large multi-batch writes via rollback (`export_document_snapshot` / `restore_document_snapshot` and mid-batch ID rollback on failure), and persists audit logs in `ingestion_events`.
2. **Staleness Detection & Dashboard Refresh (`src/health_scoring/health_calculator.py`, `src/dashboard/milestone3_dashboard.py`):**
   - `find_stale_agent_documents` flags newly indexed files missing from latest Milestone 2 agent scopes, triggers dashboard sync banners, and offers one-click **Refresh dashboard intelligence** and offline **Recalculate dashboard health** controls alongside full deliverables, milestone progress, risk severity distribution, dependency gaps, blockers, and action item tables.
