# Milestone 2 Test Report — AI Project Intelligence & Risk Advisor

## 1. Test Scope

Testing covers both **Milestone 1 regression** (PDF/DOCX/CSV/TXT extraction, text cleaning, chunking, FastEmbed embeddings, ChromaDB persistence, retrieval) and **Milestone 2 additions**:
- Scope and Deliverable Extraction Agent (`src/agents/scope_extraction_agent.py`)
- Risk Detection and Delivery Forecasting Agent (`src/agents/risk_detection_agent.py`)
- Blocker and Action Item Identification Agent (`src/agents/blocker_action_agent.py`)
- Multi-provider `LLMClient` HTTP error/timeout/JSON handling (`src/llm_client.py`)
- Pydantic v2 schema validation & citation grounding (`src/agent_models.py`, `src/agents/base_agent.py`)
- Persistent SQLite storage (`src/agent_store.py`)
- Cross-format sample corpus validation (`PDF`, `DOCX`, `CSV`, `TXT` in `data/sample_documents/`)
- Streamlit UI integration (`app.py`, `src/agent_dashboard.py`, `tests/test_ui.py`)

## 2. Test Environment

- **OS:** Windows
- **Python:** 3.12.3 (`.venv\Scripts\python.exe`)
- **Test Framework:** `pytest 9.2.0`
- **Vector Store:** ChromaDB 1.5.9 (`PersistentClient`, isolated temporary directories per test)
- **Embedding Model:** Local `fastembed 0.9.1` (`BAAI/bge-small-en-v1.5` cached in `data/model_cache/`)
- **LLM Boundary:** Scripted evidence-grounded LLM stubs and `httpx.MockTransport` HTTP stubs (no external LLM calls made during automated tests)

## 3. Unit Test Plan Matrix (Transferable to Excel Workbook)

| Test Case ID | Test Case Name | Test Objective | Preconditions | Test Steps | Expected Result | Actual Result | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **M2-UT-01** | `test_scope_extraction_extracts_all_elements_and_preserves_metadata` | Verify goal, objective, deliverable, milestone, timeline, responsibility extraction & source preservation | Sample PDF indexed in ChromaDB | Run `extract_project_scope` against indexed charter PDF | Goals, objectives, deliverables, milestones, ambiguous timeline, unassigned owner, and PDF source metadata returned and saved | Passed as expected (record saved in SQLite) | Pass |
| **M2-UT-02** | `test_scope_extraction_rejects_fabricated_chunk_and_invalid_dates` | Ensure unknown `chunk_id` and invalid dates (`2026-02-30`) fail validation | Sample TXT indexed | Supply fabricated `chunk_id` and invalid calendar date in model output | `AgentValidationError` raised on both cases | Passed as expected (`AgentValidationError` raised) | Pass |
| **M2-UT-03** | `test_scope_extraction_handles_empty_store_and_insufficient_retrieval` | Verify empty vector store and zero-match retrieval handling without calling LLM | Empty or unrelated store | Invoke `extract_project_scope` on empty store and high-threshold unrelated corpus | `RetrievalError` on empty store; `"insufficient_information"` status returned without calling LLM | Passed as expected (`llm_called == 0`) | Pass |
| **M2-UT-04** | `test_evidence_prompt_escapes_closing_tags_against_prompt_injection` | Verify closing XML evidence tags inside documents are escaped | Chunk containing `</retrieved_evidence_chunk>` | Pass adversarial chunk to `build_evidence_prompt_block` | Inner closing tag replaced with `[closed_tag]` | Passed as expected | Pass |
| **M2-UT-05** | `test_calculate_risk_severity_matrix` | Verify deterministic 3x3 risk severity calculation | None | Evaluate all 9 combinations of `Low`/`Medium`/`High` | Consistent mapping to `Low`, `Medium`, `High`, `Critical` | Passed as expected | Pass |
| **M2-UT-06** | `test_forecast_delivery_challenges_rule_outcomes` | Verify transparent rule-based delivery outlook classification | Sample risk/progress fixtures | Evaluate Insufficient, Delayed, At Risk, and On Track rule inputs | Exact expected category returned; predicted date cleared when insufficient | Passed as expected | Pass |
| **M2-UT-07** | `test_risk_detection_agent_enforces_severity_and_preserves_evidence` | Verify documented vs inferred risks, severity override, dependency gaps, challenges, and forecast | CSV and DOCX sample files indexed | Run `identify_project_risks` with mismatched raw severity `"Low"` on High/High risk | Severity recomputed to `"Critical"`, outlook set to `"Delayed"`, documented vs inferred preserved | Passed as expected | Pass |
| **M2-UT-08** | `test_risk_detection_rejects_invalid_likelihood_values` | Reject invalid likelihood enum values | Sample TXT indexed | Return `likelihood="Extreme"` from model | `AgentValidationError` raised | Passed as expected | Pass |
| **M2-UT-09** | `test_deduplicate_action_items_merges_matching_and_keeps_distinct` | Verify action item deduplication across docs without merging distinct owners/tasks | Four `ActionItem` test objects | Call `deduplicate_action_items` | Matching Priya Nair actions merged (preserving 2 sources); Rohan Verma and CI tasks kept separate | Passed as expected (`merged_count == 1`, `len == 3`) | Pass |
| **M2-UT-10** | `test_blocker_and_action_agent_preserves_missing_fields_and_separates_decisions` | Verify pending vs resolved separation, missing owners/dates, and duplicate merging | TXT and DOCX sample files indexed | Run `analyze_blockers_and_actions` and helper functions | Resolved decision excluded from pending; unassigned item marked `"Unassigned"`; 1 duplicate merged | Passed as expected | Pass |
| **M2-UT-11** | `test_blocker_agent_rejects_classified_completed_decision_as_pending` | Reject completed decisions marked inside `pending_decisions` | Sample TXT indexed | Return `decision_status="completed"` inside `pending_decisions` | `AgentValidationError` raised | Passed as expected | Pass |
| **M2-UT-12** | `test_full_cross_format_end_to_end_pipeline_and_sqlite_persistence` | Validate full pipeline across PDF, DOCX, CSV, TXT and SQLite restart persistence | All 4 files in `data/sample_documents/` | Ingest all 4 files, run all 3 agents, re-run scope, reopen `AgentResultStore` | All 4 formats cited across all 3 agents; 3 non-duplicate persisted runs reloaded cleanly | Passed as expected | Pass |
| **M2-UT-13** | `test_llm_client_error_handling_for_auth_rate_limit_timeout_and_invalid_json` | Verify API key check, 401, 429, 503, timeout, invalid JSON, fenced JSON, and OpenAI adapter | Mocked `httpx` transport | Trigger each error condition on `LLMClient.generate_json` | Typed exceptions raised; fenced JSON and OpenAI payload parsed cleanly | Passed as expected | Pass |
| **M2-UT-14** | `test_agent_store_handles_corrupted_database_cleanly` | Handle corrupted SQLite database safely | Non-SQLite file at DB path | Instantiate `AgentResultStore(corrupt_db)` | `AgentStorageError` raised cleanly | Passed as expected | Pass |
| **M2-UT-15** | `test_streamlit_app_runs_milestone2_agents_and_displays_persisted_findings` | Verify Streamlit UI runs all 3 agents and persists results | 4 sample docs indexed in `tmp_path` | Render `app.py` via `AppTest`, click all 3 agent buttons, inspect SQLite DB | Zero UI exceptions; findings displayed; all 3 runs saved in `agent_results.db` | Passed as expected | Pass |

## 4. Actual Execution Commands and Results

### Automated Test Execution
```powershell
.venv\Scripts\python.exe -m pytest -v
```
- **Observed Result:** **45 passed, 0 failed** in `14.11s` (`exit code 0`):
  - `tests/test_extractors.py`: 14 passed
  - `tests/test_text_processor.py`: 6 passed
  - `tests/test_pipeline_and_retrieval.py`: 8 passed
  - `tests/test_scope_extraction_agent.py`: 4 passed
  - `tests/test_risk_detection_agent.py`: 4 passed
  - `tests/test_blocker_action_agent.py`: 3 passed
  - `tests/test_milestone2_integration.py`: 3 passed
  - `tests/test_ui.py`: 3 passed

### Code Style Audit
```powershell
.venv\Scripts\python.exe -c "import ast, pathlib, tokenize; files = [pathlib.Path('app.py'), *sorted(pathlib.Path('src').rglob('*.py')), *sorted(pathlib.Path('tests').rglob('*.py'))]; banned = {'data1', 'data2', 'temp', 'temp2', 'foo', 'bar', 'x1', 'result1', 'test123'}; bad_names = []; comments = []; docs = []; [comments.append((str(f), tok.start[0])) for f in files for tok in tokenize.generate_tokens(f.open('r', encoding='utf-8').readline) if tok.type == tokenize.COMMENT]; [docs.append((str(f), getattr(n, 'name', 'module'))) for f in files for n in ast.walk(ast.parse(f.read_text(encoding='utf-8'))) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(n) is not None]; [bad_names.append((str(f), n.id)) for f in files for n in ast.walk(ast.parse(f.read_text(encoding='utf-8'))) if isinstance(n, ast.Name) and n.id in banned]; print('Files:', len(files), 'Comments:', comments, 'Docstrings:', docs, 'BannedNames:', bad_names)"
```
- **Observed Result:** `Files: 29 Comments: [] Docstrings: [] BannedNames: []`

### Live Streamlit Server Probe
- Started `.venv\Scripts\python.exe -m streamlit run app.py --server.headless=true --server.port=8511` and probed `/_stcore/health` and `/`.
- **Observed Result:** `HEALTH: 200 ok PAGE: 200 HAS_STREAMLIT: True`.

## 5. Genuine Defects Observed and Fixed During Milestone 2 Testing

*(Previous Milestone 1 history: zero open Milestone 1 defects at handoff; 4 Milestone 1 edge fixes documented during Milestone 1 review.)*

| Defect ID | Severity | Affected Feature | Reproduction Steps | Expected Result | Actual Result (Before Fix) | Fix Applied & Retest Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **M2-DEF-01** | Medium | Cross-format RAG retrieval (`src/agents/base_agent.py`) | Index all 4 sample docs (`PDF`, `DOCX`, `CSV`, `TXT`) and run `analyze_blockers_and_actions` | Retrieved chunks cover all 4 formats above threshold | Only 3 of 4 formats appeared in top-8 global results (DOCX missed) | Added per-unrepresented-document fallback search inside `retrieve_agent_evidence`; retest passed (4/4 formats cited) |
| **M2-DEF-02** | High | LLM Client Base URL fallback (`src/config.py`, `src/llm_client.py`) | Instantiate `LLMClient` with `AppConfig` constructed directly without explicit `llm_base_url` | Uses default Gemini/OpenAI/Ollama base URL | `llm_base_url` defaulted to `""`, causing `ValueError: unknown url type: '/models/...'` | Set default URL on `AppConfig` and added `_effective_base_url()`; retest passed |
| **M2-DEF-03** | Low | Streamlit `AppTest` isolation (`tests/test_ui.py`) | Monkeypatch `app.get_llm_client` prior to `AppTest.from_file("app.py")` | `AppTest` runs script cleanly without bare-mode side effects | Importing `app` in bare mode leaked `search_form` onto `dg_stack`, causing `StreamlitInvalidLayoutContextError` | Patched `src.llm_client.LLMClient` instead of importing `app` directly; retest passed |

## 6. Known Limitations / Items Requiring Manual Live-LLM Verification

- Automated tests validate `LLMClient` transport and error handling via `httpx.MockTransport` and agent pipelines via scripted evidence-returning stubs because no live Gemini/OpenAI API key or Ollama server is active in this environment. Running the three agents end-to-end against a live LLM provider should be verified manually once you add your API key or start local Ollama.
