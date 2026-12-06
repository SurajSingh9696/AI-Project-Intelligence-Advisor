# Milestone 3 Technical Documentation — AI Project Intelligence & Risk Advisor

## 1. Objective

Milestone 3 is the final development milestone of **AI Project Intelligence & Risk Advisor**. It extends Milestone 1 (Document Ingestion and RAG Foundation) and Milestone 2 (Scope Extraction, Risk Detection & Forecasting, and Blocker & Action Identification Agents) into one unified end-to-end application adding:

1. **Documentation Generation Agent** (`src/documentation_generation/`) producing structured, evidence-grounded User Stories, Risk Registers, and Action Item Lists with Markdown, CSV, DOCX, and PDF exports.
2. **Project Health Scoring Module** (`src/health_scoring/`) computing deterministic, transparent project health scores across **Scope Clarity**, **Timeline Risk**, and **Blocker Count**.
3. **Conversational Project Intelligence Assistant** (`src/conversational_assistant/`) providing natural-language RAG Q&A grounded in uploaded documents, Milestone 2 findings, health scores, and persisted multi-turn conversation history.
4. **Project Insights and Risk Summary Dashboard** (`src/dashboard/milestone3_dashboard.py`) integrated directly into `app.py` via six unified navigation tabs.

---

## 2. Reused Milestone 1 and Milestone 2 Infrastructure

Milestone 3 builds directly upon existing layers without duplicating ingestion, embedding, storage, or HTTP clients:

- **Document Ingestion & Retrieval (`Milestone 1`):** `document_extractor.py`, `text_processor.py`, `embedding_service.py` (`BAAI/bge-small-en-v1.5`), `vector_store.py` (ChromaDB `PersistentClient`), `ingestion_pipeline.py`, and `retrieval_service.py`.
- **Three Intelligence Agents & Grounding (`Milestone 2`):** `src/agents/base_agent.py` (`retrieve_agent_evidence`, `build_evidence_prompt_block`, `verify_source_references`), `src/agents/risk_detection_agent.py` (`calculate_risk_severity`), `src/llm_client.py` (`LLMClient`), and `src/agent_store.py` (`AgentResultStore`).

---

## 3. Milestone 3 Components

### 3.1 Documentation Generation & Export
- `src/documentation_generation/doc_generator.py`: implements `generate_user_stories`, `generate_project_risk_register`, and `generate_action_item_list`. Each combines curated ChromaDB chunk retrieval (`RetrievalService`) with persisted Milestone 2 findings (`AgentResultStore`), validates Pydantic v2 output, enforces `"As a [role], I want [capability], so that [benefit]."` formatting for user stories, recomputes deterministic 3x3 severity for risk registers, deduplicates matching risks and action items (`SequenceMatcher >= 0.80`), verifies all cited `chunk_id`s, and persists results in SQLite (`generated_documents`).
- `src/documentation_generation/doc_exporter.py`: implements `export_generated_document` converting generated records cleanly into Markdown (`.md`), UTF-8 BOM CSV (`.csv`), formatted Microsoft Word (`.docx` via `python-docx`), and multi-page ASCII/Helvetica `.pdf` documents saved under `data/generated_documents/` (kept strictly separate from `data/uploads/`).

### 3.2 Deterministic Project Health Scoring
- `src/health_scoring/health_calculator.py`: computes deterministic scores (`calculate_scope_clarity`, `calculate_timeline_risk`, `count_project_blockers`, `calculate_project_health`, `refresh_project_health`).
- Configurable weights default to **40% Scope Clarity**, **40% Timeline Health (`100 - Timeline Risk`)**, and **20% Blocker Health**, with category thresholds `Healthy >= 80`, `Needs Attention >= 60`, `At Risk >= 40`, `Critical < 40`, and `Insufficient Data` when no valid agent assessments exist.
- `input_signature` hashes indexed document hashes, agent run IDs/statuses, structured output SHA-256 digests (`output_hash`), weights, and thresholds so identical inputs reuse stored assessments while changed documents or updated agent runs trigger immediate recalculation and history persistence in `health_assessments`.

### 3.3 Conversational Project Intelligence Assistant
- `src/conversational_assistant/assistant.py`: classifies query intent (`classify_question_intent`), retrieves evidence chunks with follow-up history expansion (`retrieve_conversation_context`), passes XML-delimited `<conversation_history>`, `<project_intelligence_summary>`, and `<retrieved_evidence_chunk>` blocks to `LLMClient.generate_json`, verifies citations (`_verify_assistant_output`), enforces explicit separation of facts vs recommendations vs missing info, and persists conversation turns in SQLite (`conversation_messages`).

### 3.4 Unified Dashboard Integration
- `src/dashboard/milestone3_dashboard.py` & `app.py`: integrates all six Streamlit views into `st.tabs`:
  1. **Document Upload & Knowledge Base** (Milestone 1)
  2. **Project Intelligence Agents** (Milestone 2)
  3. **Documentation Generation** (Milestone 3)
  4. **Project Health** (Milestone 3)
  5. **Conversational Assistant** (Milestone 3)
  6. **Project Insights Dashboard** (Unified Executive Overview)

---

## 4. Configuration & Storage

New environment settings in `src/config.py` / `.env.example`:
- `GENERATED_DOCS_DIR` (defaults to `data/generated_documents`)
- `HEALTH_WEIGHT_SCOPE=0.40`, `HEALTH_WEIGHT_TIMELINE=0.40`, `HEALTH_WEIGHT_BLOCKERS=0.20`
- `HEALTH_BLOCKER_PENALTY_PER_ITEM=15.0`
- `HEALTH_THRESHOLD_HEALTHY=80.0`, `HEALTH_THRESHOLD_NEEDS_ATTENTION=60.0`, `HEALTH_THRESHOLD_AT_RISK=40.0`
- `ASSISTANT_MAX_HISTORY_TURNS=6`

Persistent storage (`data/agent_results.db` managed by `Milestone3Store` in `src/milestone3_store.py`):
- `generated_documents`
- `health_assessments`
- `conversation_messages`
