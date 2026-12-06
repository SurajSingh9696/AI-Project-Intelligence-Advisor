# Milestone 3 Test Report — AI Project Intelligence & Risk Advisor

## 1. Test Scope

Testing covers complete **Milestone 1**, **Milestone 2**, and **Milestone 3** functionality:
- **Milestone 1 Regression:** PDF/DOCX/CSV/TXT validation & extraction, text cleaning, boundary-aware overlapping chunking, local `fastembed` embeddings, ChromaDB persistence, deduplication, deletion, and similarity retrieval (`28` tests).
- **Milestone 2 Regression:** Scope Extraction, Risk Detection & Forecasting (deterministic 3x3 severity matrix & outlook rules), Blocker & Action Item Identification & deduplication, prompt-injection XML escaping, HTTP error handling, and SQLite persistence (`14` unit/integration tests + UI tests).
- **Milestone 3 Verification:**
  - Documentation Generation Agent (`user_stories`, `risk_register`, `action_items`), Pydantic format & clause-order validation, missing-role/missing-owner handling, deterministic risk severity & deduplication, fabricated `chunk_id` rejection, Unicode PDF normalization & project ID sanitization, and Markdown/CSV/DOCX/PDF exports (`7` unit tests).
  - Deterministic Project Health Scoring (`calculate_scope_clarity`, `calculate_timeline_risk`, `count_project_blockers`, `calculate_project_health`, `refresh_project_health`), weight normalization on partial data, category boundaries (`100`/`80`/`79.9`/`60`/`59.9`/`40`/`39.9`/`0`), empty-corpus reset after deletion, duplicate blocker deduplication, signature invalidation on same-second updates, and historical SQLite persistence (`6` unit tests).
  - Conversational Project Intelligence Assistant (`classify_question_intent`, `retrieve_conversation_context`, `answer_project_question`), 15-question intent routing, multi-turn follow-up context, prompt-injection escaping, insufficient-evidence short-circuiting, clarification support, hallucinated/missing citation rejection, and conversation clearing/persistence (`5` unit tests).
  - Cross-Format End-to-End Integration, 15-Question Audit Benchmark Validation across `PDF`, `DOCX`, `CSV`, and `TXT`, HTTP error translation (`503`), SQLite handle closure, and corrupt history error handling (`3` integration tests).
  - Unified 6-Tab Streamlit UI Integration via `AppTest` (`5` UI tests covering empty-search warnings, metadata display, M2 agents, insufficient health warning, doc generation buttons, 12 export download buttons, deterministic health metrics, chat input, suggested pill click, and clear-conversation).

---

## 2. Test Environment

- **OS:** Windows
- **Python:** 3.12.3 (`.venv\Scripts\python.exe`)
- **Test Framework:** `pytest 9.2.0` + `streamlit.testing.v1.AppTest` (`streamlit 1.68.0`)
- **Vector Store:** ChromaDB 1.5.9 (`PersistentClient`, isolated per-test `tmp_path` directories)
- **Embeddings:** Local `fastembed 0.9.1` (`BAAI/bge-small-en-v1.5` cached under `data/model_cache/`)
- **LLM Boundary:** Scripted evidence-grounded LLM stubs and `httpx.MockTransport` HTTP stubs

---

## 3. Milestone 3 Unit & Integration Test Plan Matrix

| Test Case ID | Test Case Name | Test Objective | Preconditions | Test Steps | Expected Result | Actual Result | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **M3-UT-01** | `test_generate_user_stories_validates_format_missing_roles_and_exports` | Validate story format, role clarification flags, grounded refs, and 4-format exports | Charter PDF & Architecture DOCX indexed | Run `generate_user_stories`, then export MD, CSV, DOCX, PDF and parse binaries with `python-docx`/`pypdf` | Stories follow `As a... I want... so that...`; missing role flagged; all 4 exports readable and isolated to `generated_documents/` | Passed (all assertions verified) | Pass |
| **M3-UT-02** | `test_user_story_rejects_invalid_story_format_and_fabricated_chunk_id` | Reject malformed stories and unknown `chunk_id` citations | Sample PDF indexed | Supply non-conforming story text and `fabricated_chunk_999` | Raises `AgentValidationError` and logs failed generation status | Passed | Pass |
| **M3-UT-03** | `test_generate_risk_register_enforces_severity_and_deduplicates_risks` | Verify 3x3 severity override, risk deduplication, and CSV/PDF export | Sample CSV tracker indexed | Return duplicate SSO sandbox risks with mismatched `"Low"` severity | Merged to 2 sequential risks (`RISK-001`, `RISK-002`); severities recomputed to `Critical` / `High` | Passed | Pass |
| **M3-UT-04** | `test_generate_action_item_list_deduplicates_and_marks_unassigned` | Merge duplicate action items and preserve unassigned/no-due-date items | Sample meeting notes TXT indexed | Run `generate_action_item_list` with duplicate assigned item and unassigned item | Merged count = `1`; unassigned status normalized to `"Unassigned"`; DOCX export valid | Passed | Pass |
| **M3-UT-05** | `test_documentation_generation_handles_empty_store_and_export_errors` | Handle 0-chunk vector store and failed/invalid export requests cleanly | Empty store & failed DB record | Invoke `generate_user_stories` and invalid `export_generated_document` calls | `RetrievalError` on empty store; `DocumentExportError` on failed/unsupported export | Passed | Pass |
| **M3-UT-06** | `test_scope_clarity_calculation_complete_and_penalized` | Verify deterministic Scope Clarity scoring and missing-info penalties | Complete and gapped `ScopeExtractionResult` fixtures | Run `calculate_scope_clarity` | `100.0` for complete scope; `72.5` for 1/2 ownership, ambiguous timeline, 2 gaps | Passed | Pass |
| **M3-UT-07** | `test_timeline_risk_calculation_is_deterministic_and_inverted_for_health` | Verify Timeline Risk rules and `100 - risk` health contribution inversion | On Track and Delayed `RiskForecastResult` fixtures | Run `calculate_timeline_risk` | On Track = `10.0` (`90.0` health); Delayed critical = clamped `100.0` (`0.0` health) | Passed | Pass |
| **M3-UT-08** | `test_blocker_counting_deduplicates_and_excludes_pending_decisions` | Verify duplicate blockers deduplicate and pending approvals are excluded | Fixture with 2 similar blockers, 1 blocked task, 2 pending decisions | Run `count_project_blockers` | `open_blocker_count=1`, `blocked_task_count=1`, `raw_count=2`, `pending=2`, score=`70.0` | Passed | Pass |
| **M3-UT-09** | `test_overall_health_weights_categories_and_partial_data` | Verify `40/40/20` weighting, category labels, partial normalization, and Insufficient Data | Full, partial, and empty fixtures | Run `calculate_project_health` | Full=`93.0 (Healthy)`, Partial=`95.0 (re-normalized)`, Empty=`None (Insufficient Data)` | Passed | Pass |
| **M3-UT-10** | `test_health_score_updates_with_signature_and_persists_history` | Verify cache hit, signature invalidation on changed M2 outputs, and history | Indexed PDF + `AgentResultStore` + `Milestone3Store` | Refresh on empty, healthy, cached rerun, then degraded M2 runs | Healthy=`93.0`, cached ID reused, Degraded=`45.0 (At Risk)`, 3 history rows persisted | Passed | Pass |
| **M3-UT-11** | `test_question_intent_classification_covers_project_categories` | Validate all 9 assistant question intent classes | None | Call `classify_question_intent` across representative queries | All 9 intents matched accurately | Passed | Pass |
| **M3-UT-12** | `test_conversational_assistant_answers_with_citations_followup_and_persistence` | Verify Q&A grounding, follow-up `<conversation_history>`, persistence, clear | CSV & TXT sample files indexed | Ask `"Are we on track?"`, follow up `"How should we resolve that blocker?"`, reload, clear | Grounded cited replies; follow-up references prior turn; 4 turns persisted and cleared cleanly | Passed | Pass |
| **M3-UT-13** | `test_conversational_assistant_handles_unrelated_question_and_prompt_injection` | Verify XML closing tag escaping and insufficient-evidence short-circuit | Injected TXT indexed | Test embedded `</retrieved_evidence_chunk>` and unrelated cafeteria query | Closing tag escaped as `[closed_tag]`; unrelated query sets `insufficient_evidence=True` | Passed | Pass |
| **M3-UT-14** | `test_conversational_assistant_rejects_empty_questions_ungrounded_answers_and_empty_store` | Guard against empty questions, empty KB, unknown `chunk_id`, uncited facts | Empty & PDF-indexed stores | Submit blank text, empty DB query, bad citation, uncited facts | `AssistantError`, `RetrievalError`, and `AgentValidationError` raised cleanly | Passed | Pass |
| **M3-UT-15** | `test_end_to_end_milestone3_pipeline_validation_and_persistence` | Validate full M1->M2->M3 flow, exports, health (`46.0`), and 9 Q&A benchmarks | All 4 `data/sample_documents/` files | Ingest 4 formats -> run 3 M2 agents -> generate & export 3 docs -> score health -> 9 Q&A queries -> reload SQLite | Health = `46.0 (At Risk)`; all 12 exports verified; all 9 Q&A queries grounded and cited; SQLite state persisted | Passed | Pass |
| **M3-UT-16** | `test_milestone3_http_transport_error_translation` | Translate HTTP `503` provider failures cleanly in doc gen & assistant | Indexed PDF + `MockTransport(503)` | Trigger HTTP `503` on doc gen and assistant | `DocumentationGenerationError` and `AssistantError` raised cleanly | Passed | Pass |
| **M3-UI-01/02** | `test_streamlit_app_displays_insufficient_health_state_before_agent_runs` & `test_streamlit_app_runs_milestone3_doc_gen_health_assistant_and_dashboard` | Verify 6-tab UI renders empty state safely and runs M2+M3 workflows | Clean store & 4-format store | Execute `AppTest`, click M2/M3 buttons, check 12 download buttons, health metrics, chat input, clear | Zero UI exceptions; health `46.0 / 100`, 12 export buttons, chat turns, and dashboard metrics verified | Passed | Pass |

---

## 4. Conversational Assistant Accuracy & Relevance Validation (`M3-UT-15`)

Validated across all 4 cross-format sample files (`sample_project_charter.pdf`, `sample_architecture_and_dependencies.docx`, `sample_risk_and_milestone_tracker.csv`, `sample_meeting_notes.txt`):

| Benchmark Question | Classified Intent | Source Documents Cited | Validation Outcome |
| :--- | :--- | :--- | :--- |
| *"Are we on track?"* | `delivery_status` | `CSV`, `TXT` | Reports M1 completed (`2026-11-25`) and M2 delayed (`14` delay days) with AI recommendations separated from facts. |
| *"What are our biggest risks?"* | `risks` | `CSV`, `TXT` | Cites vendor SSO sandbox delay, CI OOM failures, and M2 risk findings accurately. |
| *"Which blockers need immediate attention?"* | `blockers_decisions` | `CSV`, `TXT` | Identifies CI OOM (`Rohan Verma`) and SSO metadata XML (`Priya Nair`). |
| *"What deliverables are still pending?"* | `scope_deliverables` | `CSV`, `TXT` | Accurately distinguishes pending vs completed deliverables from indexed evidence. |
| *"Who is responsible for Security Audit?"* | `action_items_ownership` | `PDF` | Explicitly states **Owner not assigned** (`Security Audit Checklist`) and surfaces missing ownership without guessing. |
| *"What milestones are approaching or delayed?"* | `milestones_timelines` | `CSV`, `TXT` | Highlights M2 delayed deadline (`2026-12-18`) and M1 completion accurately. |
| *"What action items should be prioritized?"* | `action_items_ownership` | `CSV`, `TXT` | Surfaces Priya Nair's `2026-12-10` high-priority SSO metadata follow-up. |
| *"What information is missing from our project documents?"* | `missing_info` | `PDF`, `DOCX` | Correctly lists unassigned Audit Checklist, unassigned Staging cluster owner, Q1 2027 penetration test TBD, and missing reviewer due date. |
| *"How does our current project health score break down?"* | `project_health` | `CSV` | References Scope Clarity (`40%`), Timeline Risk (`40%`), Blocker Count (`20%`), and explains contributors. |

---

## 5. Observed Verification Results

- **Complete Pytest Suite:** `.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -v` -> **68 passed, 0 failed** in `36.14s`.
- **Code Style & Security Audit:** All `44` Python source and test files audited via `ast` and `tokenize` -> `0` comments, `0` docstrings, `0` banned generic identifiers, `0` hardcoded secrets, `0` dangerous eval/exec calls.
- **Live Server Probe:** Verified headless `streamlit run app.py --server.headless=true --server.port=8513` startup latency (`4390.0 ms`), HTTP `/_stcore/health` (`200 ok`), and root page load (`200`).
- **Full Audit Reports:** See `reports/Defect_Analysis_Report.md`, `reports/Final_Project_Quality_Audit.md`, and `reports/Final_Project_Completion_Report.md`.

---

## 6. Genuine Defects Observed & Fixed Across Milestones 1–3

*(Preserved Milestone 1 & 2 history: Milestone 1 resolved 4 extraction/chunking/error-handling edge cases during review; Milestone 2 resolved `M2-DEF-01` cross-format fallback retrieval, `M2-DEF-02` `LLMClient` default base URL resolution, and `M2-DEF-03` `AppTest` bare-mode isolation.)*

| Defect ID | Severity | Affected Feature | Reproduction Steps | Expected Result | Actual Result (Before Fix) | Fix Applied & Retest Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **M3-DEF-01** | High | Health Score Cache Invalidation (`src/health_scoring/health_calculator.py`) | Save updated Milestone 2 `RiskForecastResult`/`BlockerActionResult` on the same documents within the same UTC second and call `refresh_project_health` | Health score recalculates (`45.0`) because findings changed | `run_id` and 1-second `executed_at` matched prior run, returning stale cached health score (`93.0`) | Added SHA-256 `output_hash` of `latest.structured_output` to `_build_input_signature`; retest passed (`45.0`) |
| **M3-DEF-02** | High | Suggested Question Pills (`src/dashboard/milestone3_dashboard.py`) | Click a suggested pill in `st.pills(key="assistant_suggested_pills")` followed by `st.rerun()` | Submits suggested question once and clears pill selection | Selected pill value persisted in `session_state` across reruns, risking repeated re-submission | Added `_queue_suggested_question` `on_change` callback moving selection to transient queue and resetting pill to `None`; verified clean single submission |
| **M3-DEF-03** | Low | Risk Register Re-indexing & Export Check (`tests/test_documentation_generation.py`) | Deduplicate `RSK-001` and `RSK-002` in `doc_generator.py` and verify CSV export | Sequential IDs (`RISK-001`, `RISK-002`) match exported CSV | Initial unit test asserted old pre-dedup label `RSK-001` | Updated test assertion to match sequential post-dedup IDs (`RISK-001`, `RISK-002`); retest passed |
| **M3-DEF-04** | Low | Health History Dataframe Arrow Serialization (`src/dashboard/milestone3_dashboard.py`) | Render `Project health history` when `"Insufficient Data"` rows (`"N/A"`) coexist with float score rows | Clean `st.dataframe` rendering without PyArrow conversion warnings | PyArrow emitted `"Could not convert 'N/A' with type str: tried to convert to double"` log notices | Consistently formatted numeric score history cells as strings (`f"{score:.1f}"` / `"N/A"`); warnings eliminated |

---

## 7. Known Limitations Requiring Manual Live-LLM Verification

- No live external Gemini/OpenAI API key or running Ollama daemon is present inside the sandboxed test environment. Therefore, live multi-turn LLM inference latency, prompt adherence on arbitrary unseen user documents, and real-world API quota behavior should be verified manually after configuring `.env`.
