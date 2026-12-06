# Milestone 2 Technical Documentation

## 1. Objective

Milestone 2 extends the Milestone 1 RAG pipeline of **AI Project Intelligence & Risk Advisor** with three specialized, evidence-grounded intelligence agents that analyze indexed project documents (`PDF`, `DOCX`, `CSV`, `TXT`) to extract project scope, detect schedule risks and dependency gaps, forecast delivery outlook, and identify pending decisions, blockers, and action items.

## 2. Scope of Implementation

Implemented in Milestone 2:
- Centralized multi-provider LLM client (`src/llm_client.py`) and environment settings (`src/config.py`, `.env.example`).
- Pydantic v2 data schemas (`src/agent_models.py`) with strict field, type, enum, calendar date, and source citation validation.
- Shared RAG retrieval, prompt-injection defense, and source-grounding verification (`src/agents/base_agent.py`).
- Scope and Deliverable Extraction Agent (`src/agents/scope_extraction_agent.py`).
- Risk Detection and Delivery Forecasting Agent (`src/agents/risk_detection_agent.py`).
- Blocker and Action Item Identification Agent (`src/agents/blocker_action_agent.py`).
- Persistent SQLite storage for agent runs (`src/agent_store.py`).
- Streamlit dashboard integration under **Project Intelligence Agents** (`src/agent_dashboard.py`, `app.py`).
- Cross-format synthetic sample documents (`data/sample_documents/`) and automated unit, integration, and UI tests (`tests/`).

Excluded (Milestone 3 boundary):
- Automated Word/PDF/Markdown report generation agent.
- Overall project health score / scorecard dashboard.
- Multi-turn conversational RAG assistant.

## 3. Functional & Non-Functional Requirements Mapping

- **Functional:** Extracts goals, secondary objectives, deliverables, milestones, timelines, responsibilities, schedule risks, dependency gaps, delivery challenges, delivery outlook, pending vs resolved decisions, unresolved blockers, and deduplicated action items.
- **Non-Functional:**
  - **Modularity:** Each agent resides in its own module under `src/agents/`, decoupled from `LLMClient` transport and UI rendering.
  - **Persistence:** ChromaDB retains vector chunks and `data/agent_results.db` retains agent runs across application restarts.
  - **Reliability & Security:** Environment-only API keys, sanitized error logs, XML-delimited untrusted document blocks, and deterministic validation/scoring overrides.

## 4. Existing Milestone 1 Integration

Milestone 2 reuses Milestone 1 without duplicating ingestion, chunking, embedding, or vector storage:
- `DocumentIngestionPipeline` and `document_extractor.py` continue handling `PDF`, `DOCX`, `CSV`, and `TXT`.
- `EmbeddingService` (`BAAI/bge-small-en-v1.5`) and `VectorStore` (ChromaDB `PersistentClient`) remain unchanged as the single vector knowledge base.
- `RetrievalService.search` serves all agent evidence queries.

## 5. Agent Workflows

### 5.1 Scope Extraction Workflow
`extract_project_scope` retrieves top matching chunks across 5 scope queries -> builds `<retrieved_evidence_chunk>` prompt -> invokes `LLMClient.generate_json` -> validates `ScopeExtractionResult` -> verifies every `chunk_id` against retrieved chunks -> saves record to `agent_results.db`.

### 5.2 Risk Detection & Delivery Forecasting Workflow
`identify_project_risks` retrieves chunks across 4 risk/schedule queries -> invokes `LLMClient.generate_json` -> validates `RiskForecastResult` -> verifies citations -> recomputes `severity = calculate_risk_severity(likelihood, impact)` via the 3x3 risk matrix -> evaluates `delivery_forecast` via `forecast_delivery_challenges` -> saves record to `agent_results.db`.

### 5.2.1 Risk Scoring Method
- Likelihood and Impact each map to integers: `Low = 1`, `Medium = 2`, `High = 3`.
- `Severity Score = Likelihood * Impact` (range 1–9):
  - `1–2` -> `Low`
  - `3–4` -> `Medium`
  - `6` -> `High`
  - `9` -> `Critical`
- These categories reflect structured qualitative risk triage, not statistical probabilities.

### 5.2.2 Delivery Forecasting Rules
- `Insufficient Information`: Assigned when neither timeline/progress signals nor risk/dependency evidence exist; `predicted_delivery_date` is always `None`.
- `Delayed`: Assigned when explicit missed/slipped deadlines or critical documented schedule risks are found.
- `At Risk`: Assigned when Medium/High/Critical risks, dependency gaps, or delivery challenges exist without confirmed missed deadlines.
- `On Track`: Assigned when documented timeline/progress signals exist with no Medium+ risks or dependency gaps.

### 5.3 Blocker & Action Item Workflow
`analyze_blockers_and_actions` retrieves chunks across 4 decision/blocker/action queries -> invokes `LLMClient.generate_json` -> validates `BlockerActionResult` (ensuring resolved decisions are separate from pending decisions and unassigned items are labelled `Unassigned`) -> verifies citations -> runs `deduplicate_action_items` -> saves record to `agent_results.db`.

## 6. Storage Approach

`AgentResultStore` (`src/agent_store.py`) manages `data/agent_results.db` with two tables:
- `agent_runs`: stores `run_id`, `agent_type`, `project_id`, `source_scope_hash`, `source_document_ids_json`, `source_document_names_json`, `structured_output_json`, `executed_at`, `model_identifier`, `processing_status`, and `error_message`.
- `agent_run_documents`: foreign-keyed join table linking `run_id` to `(document_id, file_name)`.
Duplicate runs for identical `(agent_type, project_id, source_scope_hash)` replace the prior row rather than duplicating records.

## 7. Error Handling & Security

- **Error Handling:** Typed exceptions (`LLMConfigurationError`, `LLMAuthenticationError`, `LLMRateLimitError`, `LLMTimeoutError`, `LLMProviderError`, `LLMResponseError`, `AgentValidationError`, `AgentStorageError`, `RetrievalError`) produce readable UI error alerts and log diagnostics without printing credentials.
- **Security:** API keys live only in environment variables/`.env` (excluded via `.gitignore`); retrieved document text is escaped and delimited as untrusted data inside prompts; fabricated citations fail strict verification.

## 8. Testing & Limitations

- Verified with 45+ automated `pytest` tests covering extractors, chunking, FastEmbed embeddings, ChromaDB persistence, all three agents, HTTP error states, SQLite persistence, and Streamlit `AppTest` UI workflows.
- **Limitations:** Running live agent extraction requires either an external LLM API key (`GEMINI_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`) or a running local Ollama instance; scanned/image-only PDFs remain unsupported without OCR.
