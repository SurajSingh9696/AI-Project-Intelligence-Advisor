# Milestone 2 Review Report — AI Project Intelligence & Risk Advisor

**Audit Date:** 2026-12-06  
**Scope:** Independent verification of Milestone 2 implementation (`src/agents/`, `src/llm_client.py`, `src/agent_models.py`, `src/agent_store.py`, `src/agent_dashboard.py`) and integration with Milestone 1.

---

## 1. Executive Summary

All three Milestone 2 agents (Scope & Deliverable Extraction, Risk Detection & Delivery Forecasting, and Blocker & Action Item Identification) are implemented, wired into Milestone 1 `RetrievalService` and `VectorStore`, persisted cleanly in `data/agent_results.db` (`AgentResultStore`), and integrated inside `app.py`. All deterministic agent rules, schema validation checks, cross-format sample retrieval checks (`PDF`, `DOCX`, `CSV`, `TXT`), HTTP error handlers (`httpx.MockTransport`), and UI interactions passed automated testing. Live LLM inference remains unexecuted inside this environment because no `.env` API key or local Ollama server is active.

---

## 2. Requirement-by-Requirement Verification

### 2.1 Scope and Deliverable Extraction Agent (`src/agents/scope_extraction_agent.py`)
- **Requirement:** Extract goals, objectives, scope, deliverables, milestones, timelines, responsibilities, requirements context, missing info, and preserve source evidence without fabricating items.
- **Implementation Status:** Implemented (`extract_project_scope`, `_verify_scope_output`, `ScopeExtractionResult`).
- **Tests Performed:** `tests/test_scope_extraction_agent.py` (4 tests), `tests/test_milestone2_integration.py`, `tests/test_ui.py`.
- **Actual Result:** Extracted goals, objectives, deliverables (`main_deliverable`, `software_module`, `document_or_report`), milestones with ISO dates, ambiguous timeline preservation (`is_ambiguous=True`), unassigned ownership (`unassigned`), and rejected fabricated `chunk_id`s and invalid dates (`2026-02-30`).
- **Evidence:** `pytest` passed; verified outputs persisted in `agent_runs` SQLite table across simulated restart.
- **Defects Identified:**
  - Shared `AgentResultStore` SQLite handle lock leak on Windows (`AUD-DEF-01`) and `ORDER BY executed_at DESC` tie-break limitation (`AUD-DEF-04`) — fixed and verified.
  - Observation (Minor): `ScopeExtractionResult` captures requirements inside `deliverables`/`project_goals` rather than a dedicated `requirements` field (compatible with original Milestone 2 schema).
- **Final Status:** Verified with scripted LLM stubs (Conditional on live LLM key for live model inference).

### 2.2 Risk Detection and Delivery Forecasting Agent (`src/agents/risk_detection_agent.py`)
- **Requirement:** Identify schedule risks, dependency gaps, delivery challenges, apply severity scoring, forecast delivery only when justified, communicate uncertainty, preserve citations.
- **Implementation Status:** Implemented (`identify_project_risks`, `calculate_risk_severity`, `forecast_delivery_challenges`, `RiskForecastResult`).
- **Tests Performed:** `tests/test_risk_detection_agent.py` (4 tests), `tests/test_milestone2_integration.py`.
- **Actual Result:** Verified all 9 matrix pairs in `calculate_risk_severity` (`Low`, `Medium`, `High`, `Critical`), deterministic rule outlook categories (`Insufficient Information`, `Delayed`, `At Risk`, `On Track`), clearance of `predicted_delivery_date` when insufficient, separation of `origin="documented"` vs `"inferred"`, and rejection of invalid enum values (`likelihood="Extreme"`).
- **Defects Identified:** `AUD-DEF-01` (`AgentResultStore` handle closure) — fixed and retested.
- **Final Status:** Verified with scripted LLM stubs (Conditional on live LLM key for live model inference).

### 2.3 Blocker and Action Item Identification Agent (`src/agents/blocker_action_agent.py`)
- **Requirement:** Extract unresolved blockers, separate pending vs resolved decisions, extract action items with owners/dates/priority/status, deduplicate overlaps, avoid guessing missing fields.
- **Implementation Status:** Implemented (`analyze_blockers_and_actions`, `identify_project_blockers`, `extract_assigned_action_items`, `deduplicate_action_items`, `BlockerActionResult`).
- **Tests Performed:** `tests/test_blocker_action_agent.py` (3 tests), `tests/test_milestone2_integration.py`.
- **Actual Result:** Resolved decisions excluded from `pending_decisions`; completed decision marked as `pending` rejected via `AgentValidationError`; missing owner normalized to `status="Unassigned"` and `due_date=None`; matching cross-document actions merged (`duplicate_actions_merged_count == 1`) while distinct owners/tasks stayed separate.
- **Defects Identified:** `AUD-DEF-01` (`AgentResultStore` handle closure) — fixed and retested.
- **Final Status:** Verified with scripted LLM stubs (Conditional on live LLM key for live model inference).

### 2.4 Milestone 2 Infrastructure & Client Reliability (`src/llm_client.py`, `src/agents/base_agent.py`, `src/agent_store.py`)
- **Implementation Status:** Implemented multi-provider `LLMClient` (`gemini`, `openai_compatible`, `ollama`), XML-escaped evidence prompting (`build_evidence_prompt_block`), multi-document fallback coverage (`retrieve_agent_evidence`), and SQLite persistence (`AgentResultStore`).
- **Actual Result:** Verified HTTP `401`, `429`, `503`, timeouts, malformed JSON, fenced JSON extraction, OpenAI payload parsing, and XML closing tag escaping (`[closed_tag]`). Fixed corrupt SQLite init vs handle-close interaction (`AUD-DEF-01`) while preserving exact `AgentStorageError("Could not initialize...")` behavior verified by `test_agent_store_handles_corrupted_database_cleanly`.
- **Final Status:** **Verified cleanly (live network calls blocked by missing API keys / Ollama daemon).**
