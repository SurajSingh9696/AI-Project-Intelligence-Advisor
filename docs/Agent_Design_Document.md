# Agent Design Document — Milestone 2

## 1. Overview

Milestone 2 introduces a modular three-agent layer built directly on top of Milestone 1's `RetrievalService` and `VectorStore`. All three agents share the retrieval, prompt-injection protection, schema validation, source verification, and SQLite persistence infrastructure, while keeping domain prompts and deterministic post-processing separated cleanly per agent.

## 2. Shared Agent Infrastructure (`src/agents/base_agent.py` & `src/llm_client.py`)

- **Retrieval Process (`retrieve_agent_evidence`):**
  1. Checks `vector_store.get_total_chunk_count()`; fails fast with `RetrievalError` if no documents are indexed.
  2. Executes agent-specific queries through `RetrievalService.search(..., top_k=config.agent_retrieval_top_k, min_similarity_threshold=config.agent_min_similarity_threshold, document_id=document_id)`.
  3. Deduplicates retrieved `RetrievedChunk` objects by `chunk_id` (retaining highest similarity).
  4. When `document_id is None`, queries any indexed document not yet represented in the global top-k pool so concise CSV/DOCX/TXT files are not starved by larger PDFs.
  5. Sorts chunks by `(file_name, chunk_index)`.
- **Prompt Grounding (`build_evidence_prompt_block`):**
  - Wraps each chunk in `<retrieved_evidence_chunk chunk_id="..." document_id="..." file_name="..." file_type="..." source_location="..." page_number="...">...</retrieved_evidence_chunk>` after escaping any closing tag inside document text.
- **Citation Verification (`verify_source_references`):**
  - Ensures every cited `chunk_id` exists in the retrieved chunk map and overwrites `document_id`, `file_name`, `file_type`, `source_location`, and `page_number` from verified ground-truth chunk metadata. Raises `AgentValidationError` if a fabricated `chunk_id` is cited.

---

## 3. Scope and Deliverable Extraction Agent (`src/agents/scope_extraction_agent.py`)

- **Purpose:** Extract structured project scope elements grounded in uploaded documents without inventing missing goals, dates, or owners.
- **Entry Point:** `extract_project_scope(retrieval_service, llm_client, agent_store, config, project_id="default_project", document_id=None)`
- **Retrieval Queries:** 5 targeted queries covering goals/objectives/purpose, deliverables/modules/reports, milestones/activities/status, timelines/deadlines/constraints, and responsibilities/owners/teams.
- **Processing Logic:**
  1. Retrieves evidence chunks via `retrieve_agent_evidence`; returns `"insufficient_information"` and persists it without calling the LLM if 0 chunks qualify.
  2. Sends evidence and strict extraction instructions to `llm_client.generate_json(...)`.
  3. Validates output via `ScopeExtractionResult` (ensuring `is_explicitly_completed` can only be `True` when `completion_status == "completed"`, checking ISO calendar date validity, preserving exact date wording for ambiguous timelines, and enforcing `source_references`).
  4. Grounds all citations via `verify_source_references`.
  5. Persists run via `AgentResultStore.save_run("scope_extraction", ...)`.
- **Outputs:** `(ScopeExtractionResult, AgentRunRecord)`.
- **Error Handling:** `RetrievalError` (empty corpus), `LLMProviderError` subclasses (auth, rate limit, timeout, malformed JSON), `AgentValidationError` (invalid schema or fabricated citations), `AgentStorageError` (DB errors); failed runs record `processing_status="failed"` with sanitized error message.

---

## 4. Risk Detection and Delivery Forecasting Agent (`src/agents/risk_detection_agent.py`)

- **Purpose:** Identify grounded schedule risks, dependency gaps, and delivery challenges; score risk severity consistently; and compute a rule-based delivery outlook.
- **Entry Points:**
  - `identify_project_risks(retrieval_service, llm_client, agent_store, config, project_id="default_project", document_id=None)`
  - `calculate_risk_severity(likelihood, impact) -> RiskSeverity`
  - `forecast_delivery_challenges(schedule_risks, dependency_gaps, delivery_challenges, delivery_forecast) -> DeliveryForecast`
- **Retrieval Queries:** 4 targeted queries covering schedule delays/deadlines/testing, dependency gaps/prerequisites/vendors, delivery challenges/bottlenecks/resource limits, and milestone progress/forecast status.
- **Processing Logic:**
  1. Retrieves grounded chunks via `retrieve_agent_evidence`.
  2. Requests structured JSON distinguishing `origin="documented"` vs `origin="inferred"` and separating AI `recommended_mitigation` from documented project decisions.
  3. Validates via `RiskForecastResult` and verifies all `SourceReference` objects.
  4. Recomputes every risk's `severity` deterministically using the 3x3 matrix (`Low=1`, `Medium=2`, `High=3`): `score <= 2 -> Low`, `3..4 -> Medium`, `6 -> High`, `9 -> Critical`.
  5. Computes `delivery_forecast.outlook` via deterministic rules in `forecast_delivery_challenges`:
     - `Insufficient Information` when neither progress/deadline signals nor risk/gap evidence exist (`predicted_delivery_date` cleared to `None`).
     - `Delayed` when explicit missed/slipped deadlines or critical documented schedule risks exist.
     - `At Risk` when Medium/High/Critical risks, dependency gaps, or delivery challenges exist without confirmed missed deadlines.
     - `On Track` when documented progress/timeline signals exist with no medium-to-critical risks or dependency gaps.
  6. Persists run via `AgentResultStore.save_run("risk_forecasting", ...)`.

---

## 5. Blocker and Action Item Identification Agent (`src/agents/blocker_action_agent.py`)

- **Purpose:** Extract pending/unclear decisions (excluding already resolved ones), unresolved blockers, and assigned/unassigned action items across meeting notes, updates, and project documents.
- **Entry Points:**
  - `analyze_blockers_and_actions(...) -> tuple[BlockerActionResult, AgentRunRecord]`
  - `identify_project_blockers(...) -> list[UnresolvedBlocker]`
  - `extract_assigned_action_items(...) -> list[ActionItem]`
  - `deduplicate_action_items(action_items) -> tuple[list[ActionItem], int]`
- **Retrieval Queries:** 4 queries covering pending decisions/approvals, unresolved blockers/technical/missing inputs, assigned/unassigned action items & due dates, and completed decisions/latest updates.
- **Processing Logic:**
  1. Retrieves evidence via `retrieve_agent_evidence`.
  2. Prompts model to place completed decisions in `resolved_decisions` and only open/unclear approvals in `pending_decisions` (schema enforces `decision_status in ("pending", "unclear")`).
  3. Normalizes missing action owners (`assigned_person=None` sets `status="Unassigned"` if `Unknown`) and leaves missing `due_date` as `None`.
  4. Grounds all citations via `verify_source_references`.
  5. Runs `deduplicate_action_items`: compares normalized action descriptions (`SequenceMatcher >= 0.82`) alongside owner compatibility (`_owners_compatible`) and task compatibility (`_tasks_compatible`), merging duplicates while preserving all unique `source_documents` and `source_references` and never merging actions with different owners or distinct tasks.
  6. Persists run via `AgentResultStore.save_run("blocker_action", ...)`.

## 6. Dependency Summary

- Depends on Milestone 1: `RetrievalService`, `VectorStore`, `EmbeddingService`, `AppConfig`, `RetrievedChunk`, `PipelineError`.
- New dependencies: `httpx` (HTTP transport in `LLMClient`), `pydantic` (schema validation), `sqlite3` (stdlib persistence in `AgentResultStore`).
