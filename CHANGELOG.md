# Changelog

All notable changes to **AI Project Intelligence & Risk Advisor** are documented in this file.

## [Milestone 4] - 2026-12-14

### Added
- **Incremental Document Upload & Atomic Rollback (`src/models.py`, `src/vector_store.py`, `src/ingestion_pipeline.py`, `src/milestone3_store.py`, `app.py`)**:
  - Extended `IngestionResult` with `is_incremental`, `replaced_document_id`, and `ingestion_timestamp` while keeping existing `"indexed"`, `"reprocessed"`, and `"skipped_duplicate"` statuses intact.
  - Added `replace_same_filename` (default `False` to prevent silent overwrites), mid-batch `VectorStore.add_chunks` rollback on failure, and `export_document_snapshot` / `restore_document_snapshot` protection when reprocessing existing documents.
  - Added `IngestionEventRecord` and persistent SQLite table `ingestion_events`, automatic `refresh_project_health` synchronization, workflow stale notices, and an expandable **Incremental upload and update log** inside `app.py`.
- **Completed Project Insights & Risk Summary Dashboard (`src/health_scoring/health_calculator.py`, `src/dashboard/milestone3_dashboard.py`)**:
  - Added `find_stale_agent_documents` comparing latest agent run scopes against indexed ChromaDB documents.
  - Completed `render_project_insights_dashboard` with empty-state guidance, incremental staleness warnings, **"Refresh dashboard intelligence"** & **"Recalculate dashboard health"** actions, dimension health progress bars, Key Deliverables & Milestone Progress tables, Risk Severity chart, Dependency Gaps, Pending Blockers/Decisions/Action Items tables, and supporting risk evidence expanders.
- **End-to-End Tests, Technical Docs & Demonstration Guide (`tests/`, `docs/`, `reports/`)**:
  - Added `tests/test_milestone4_incremental_and_dashboard.py` (3 E2E/rollback/persistence tests) and extended `tests/test_ui.py` with incremental stale-banner & dashboard refresh UI verification (**72 passed, 0 failed**).
  - Added `docs/Milestone_4_Technical_Documentation.md` and `docs/Final_Demonstration_Guide.md`, and updated `reports/Final_Project_Completion_Report.md` through Milestone 4.

## [Milestone 3] - 2026-12-06

### Added
- **Documentation Generation & Multi-Format Export (`src/documentation_generation/`)**:
  - Added `doc_generator.py` (`generate_user_stories`, `generate_project_risk_register`, `generate_action_item_list`) grounded in ChromaDB chunks and Milestone 2 agent outputs with strict Pydantic validation, sequential IDs (`US-001`, `RISK-001`, `ACT-001`), risk/action deduplication, deterministic severity enforcement, and clarification/recommendation flags.
  - Added `doc_exporter.py` (`export_generated_document`) exporting generated artifacts to Markdown (`.md`), CSV (`.csv`), Microsoft Word (`.docx`), and multi-page `.pdf` stored under `data/generated_documents/`.
- **Deterministic Project Health Scoring (`src/health_scoring/health_calculator.py`)**:
  - Added `calculate_scope_clarity` (40%), `calculate_timeline_risk` (40%), `count_project_blockers` (20%, deduplicating blockers and excluding pending decisions), `calculate_project_health`, and `refresh_project_health`.
  - Added configurable weights/thresholds in `src/config.py`, SHA-256 `output_hash` input-signature tracking, partial/insufficient-data handling, and historical trend tracking.
- **Conversational Project Intelligence Assistant (`src/conversational_assistant/assistant.py`)**:
  - Added intent classification (`classify_question_intent`), follow-up history context retrieval (`retrieve_conversation_context`), XML prompt-injection escaping, citation grounding checks, and persisted multi-turn Q&A (`answer_project_question`).
- **Unified Dashboard & Persistent SQLite Store (`src/milestone3_models.py`, `src/milestone3_store.py`, `src/dashboard/milestone3_dashboard.py`, `app.py`)**:
  - Extended `data/agent_results.db` with `generated_documents`, `health_assessments`, and `conversation_messages` tables.
  - Organized the Streamlit app into six tabs (**Document Upload & Knowledge Base**, **Project Intelligence Agents**, **Documentation Generation**, **Project Health**, **Conversational Assistant**, and **Project Insights Dashboard**).
- **Automated Tests, Audit Corrections & Final Documentation (`tests/`, `docs/`, `reports/`)**:
  - Added Milestone 3 unit, cross-format integration, 15-question Q&A benchmark validation, database integrity, and Streamlit `AppTest` UI tests (**68 passed, 0 failed** in `36.14s` with `-W error::ResourceWarning`).
  - Resolved independent audit findings across SQLite connection lifecycle closing (`AgentResultStore`, `Milestone3Store`), corrupt JSON payload wrapping, 15-question intent routing, strict assistant citation validation, PDF Unicode typography normalization & path sanitization, sequential user-story clause ordering, empty-corpus health reset after document deletion, and UI corpus staleness indicators.
  - Added Milestone 3 technical/design docs plus complete review, integration, regression, defect, quality audit, and completion reports under `docs/` and `reports/`.

## [Milestone 2] - 2026-12-06

### Added
- **Centralized LLM Configuration & Client** (`src/config.py`, `src/llm_client.py`, `.env.example`):
  - Added multi-provider structured JSON LLM client (`LLMClient`) supporting Google Gemini (`gemini`), OpenAI-compatible APIs (`openai_compatible`), and local Ollama (`ollama`) using `httpx`.
  - Added explicit handling for missing credentials, authentication failures (`401`/`403`), rate limits (`429`), request timeouts, provider connection errors, and malformed JSON responses.
- **Validated Agent Schemas** (`src/agent_models.py`):
  - Added Pydantic v2 schemas for `ScopeExtractionResult`, `RiskForecastResult`, `BlockerActionResult`, `SourceReference`, and `AgentRunRecord`.
  - Added calendar date validation, completion-flag consistency rules, and unassigned/missing owner normalization.
- **RAG-Grounded Intelligence Agents** (`src/agents/`):
  - `src/agents/base_agent.py`: shared multi-query RAG retrieval reusing Milestone 1 `RetrievalService`, cross-document coverage, XML-delimited prompt-injection protection, and strict `chunk_id`/metadata grounding verification.
  - `src/agents/scope_extraction_agent.py`: `extract_project_scope` for goals, objectives, deliverables, milestones, timelines (with ambiguity preservation), responsibilities, and missing scope info.
  - `src/agents/risk_detection_agent.py`: `identify_project_risks`, deterministic 3x3 `calculate_risk_severity`, and rule-based `forecast_delivery_challenges` (`On Track`, `At Risk`, `Delayed`, `Insufficient Information`) separating documented vs inferred findings.
  - `src/agents/blocker_action_agent.py`: `analyze_blockers_and_actions`, `identify_project_blockers`, `extract_assigned_action_items`, and cross-document `deduplicate_action_items` separating resolved vs pending decisions and preserving missing owners/due dates.
- **Persistent Agent Results Storage** (`src/agent_store.py`):
  - Added SQLite storage (`data/agent_results.db`) with `agent_runs` and `agent_run_documents` tables, duplicate run replacement per `(agent_type, project_id, source_scope_hash)`, and restart persistence.
- **Streamlit UI Integration** (`src/agent_dashboard.py`, `app.py`):
  - Added the **Project Intelligence Agents** section with document scope filtering, status badges, run/refresh controls, structured findings views, and expandable source evidence cards.
- **Sample Documents, Automated Tests, and Documentation**:
  - Added synthetic cross-format sample files in `data/sample_documents/` (`PDF`, `DOCX`, `CSV`, `TXT`).
  - Added unit, integration, and UI tests (`45 passed`) and Milestone 2 documentation under `docs/` and `reports/`.

## [Milestone 1] - 2026-12-05

### Added
- Multi-format document ingestion and validation (`src/document_extractor.py`) for `PDF`, `DOCX`, `CSV`, and `TXT`.
- Text cleaning and boundary-aware overlapping chunking (`src/text_processor.py`).
- Local transformer embeddings (`BAAI/bge-small-en-v1.5` via `fastembed`) in `src/embedding_service.py`.
- Persistent local ChromaDB vector storage (`src/vector_store.py`), SHA-256 duplicate prevention, reprocessing, and deletion (`src/ingestion_pipeline.py`).
- Cosine similarity retrieval (`src/retrieval_service.py`) and Streamlit interface (`app.py`).
- Milestone 1 unit, integration, and UI tests plus [README.md](README.md) and [docs/rag_pipeline.md](docs/rag_pipeline.md).
