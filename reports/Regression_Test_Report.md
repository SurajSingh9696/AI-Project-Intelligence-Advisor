# Regression Test Report — AI Project Intelligence & Risk Advisor

**Audit Date:** 2026-12-06  
**Purpose:** Confirm Milestone 1 baseline stability and complete Milestone 2 + Milestone 3 functionality after all audit fixes cleanly applied.

---

## 1. Test Execution Summary

- **Final Verified Command:**
  ```powershell
  .venv\Scripts\python.exe -W error::ResourceWarning -m pytest -v
  ```
- **Total Tests Collected:** **68**
- **Passed:** **68**
- **Failed:** **0**
- **Skipped:** **0**
- **Blocked (Automated):** **0** *(Live external LLM API inference tests are not included in automated suite due to missing API credentials / Ollama daemon and require manual post-configuration verification).*
- **Execution Duration:** **`36.14s`**

---

## 2. Suite-by-Suite Regression Breakdown

| Test File | Scope Covered | Passed | Failed |
| :--- | :--- | :---: | :---: |
| `tests/test_extractors.py` | **M1 Regression:** PDF (multi-page, encrypted, image-only, corrupt, spoofed), DOCX (paragraphs, headings, tables, invalid ZIP), CSV (empty cells, ragged rows, malformed, header-only), TXT (UTF-8/CP1252, binary rejection), disk path checks, size/extension/filename sanitization | 14 | 0 |
| `tests/test_text_processor.py` | **M1 Regression:** Text normalization, control character stripping, boundary chunking, chunk overlap, invalid config rejection, sequence & metadata retention | 6 | 0 |
| `tests/test_pipeline_and_retrieval.py` | **M1 Regression:** Real FastEmbed `BAAI/bge-small-en-v1.5` vector generation, init failure handling, ChromaDB persistence across restarts, document-scoped search filtering, unrelated threshold filtering, duplicate hash skip/reprocess/delete, retrieval error handling | 8 | 0 |
| `tests/test_scope_extraction_agent.py` | **M2 Regression:** Scope extraction across fields & metadata, fabricated `chunk_id` & invalid date rejection, empty store & insufficient retrieval, XML prompt-injection escaping | 4 | 0 |
| `tests/test_risk_detection_agent.py` | **M2 Regression:** 3×3 severity matrix, deterministic outlook forecasting rules, severity override & documented/inferred distinction, invalid likelihood rejection | 4 | 0 |
| `tests/test_blocker_action_agent.py` | **M2 Regression:** Action deduplication merging/non-merging, missing owner/due date preservation, completed-as-pending decision rejection | 3 | 0 |
| `tests/test_milestone2_integration.py` | **M2 Regression:** 4-format E2E agent pipeline & SQLite restart reload, `LLMClient` HTTP `401`/`429`/`503`/timeout/JSON/fenced JSON/OpenAI parsing, corrupted DB error handling | 3 | 0 |
| `tests/test_documentation_generation.py` | **M3 Verification:** User stories, risk register, action item generation, missing role/owner normalization, out-of-order story clause rejection, fabricated `chunk_id` rejection, MD/CSV/DOCX/PDF export verification, PDF Unicode normalization, project ID path sanitization, empty store & export errors | 7 | 0 |
| `tests/test_project_health_scoring.py` | **M3 Verification:** Scope clarity math, timeline risk & inverted health contribution, duplicate blocker deduplication & pending-decision exclusion, `40/40/20` weighting, category boundaries (`100`/`80`/`79.9`/`60`/`59.9`/`40`/`39.9`/`0`), partial & insufficient-data handling, same-second signature invalidation, health reset to `Insufficient Data` after document deletion | 6 | 0 |
| `tests/test_conversational_assistant.py` | **M3 Verification:** Intent classification across all categories & all 15 audit questions, follow-up context & conversation persistence/clearing, prompt-injection XML escaping & unrelated short-circuit, clarification handling, rejection of blank queries, empty store, fabricated `chunk_id`, and ungrounded replies without citations | 5 | 0 |
| `tests/test_milestone3_integration.py` | **M3 Verification:** Full M1→M2→M3 E2E pipeline across 4 sample formats, 12 exports, deterministic health (`46.0 / At Risk`), all 15 audit Q&A benchmarks, SQLite restart persistence, HTTP `503` error translation, SQLite handle cleanup & corrupt JSON history errors | 3 | 0 |
| `tests/test_ui.py` | **M1–M3 UI Regression:** Empty search warning, clean chunk metadata display, Milestone 2 agent execution & SQLite persistence, pre-agent `Insufficient Data` UI warning, Milestone 3 doc gen + 12 download buttons + health metrics + chat input + suggested pill + clear conversation + dashboard metrics | 5 | 0 |

---

## 3. Milestone 1 Functional Checklist (All Passed)

1. PDF, DOCX, CSV, TXT upload and content-signature validation: **PASS**
2. Text extraction preserving locations/pages/tables/rows: **PASS**
3. Text cleaning, chunking, and overlapping window preservation: **PASS**
4. Real local `BAAI/bge-small-en-v1.5` embedding generation (`384` dims): **PASS**
5. Persistent ChromaDB vector store (`PersistentClient`) & cosine search: **PASS**
6. Duplicate skipping, reprocessing, deletion, and clean error reporting: **PASS**
7. Legacy tab UI integration preserving upload/index/search/delete workflows: **PASS**
