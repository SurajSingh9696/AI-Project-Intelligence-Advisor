# Conversational Project Intelligence Assistant Design (`src/conversational_assistant/`)

## 1. Objective

The Conversational Project Intelligence Assistant provides interactive, evidence-backed natural-language Q&A grounded simultaneously in Milestone 1 retrieved document chunks, Milestone 2 agent findings, and Milestone 3 project health assessments.

---

## 2. Intent Classification & Context Assembly

1. **Empty Input Validation:** Blank or whitespace-only queries immediately raise `AssistantError` before any retrieval or LLM invocation.
2. **Intent Classification (`classify_question_intent`):** Maps user questions into targeted intents for focused query expansion and response structuring:
   - `project_health` (`health`, `score`, `clarity`, `timeline risk`, `at risk`, `needs attention`)
   - `blockers_decisions` (`blocker`, `blocked`, `pending decision`, `waiting for approval`, `approval`, `decision`)
   - `action_items_ownership` (`action`, `responsible`, `owner`, `assigned`, `priority`, `todo`, `task`, `tasks`, `pending`)
   - `delivery_status` (`on track`, `delayed`, `behind`, `forecast`, `outlook`, `delivery delay`)
   - `risks` (`risk`, `dependency`, `dependencies`, `delay`)
   - `milestones_timelines` (`milestone`, `deadline`, `due`, `timeline`, `date`, `approaching`)
   - `scope_deliverables` (`deliverable`, `goal`, `objective`, `scope`)
   - `missing_info` (`missing`, `gap`, `unavailable`, `incomplete`)
   - `general_project_query` (fallback)
3. **Follow-Up Query Expansion (`_expand_followup_queries`):** When conversational pronouns or referents appear (`that`, `those`, `it`, `next`, `second`, `who is responsible`, etc.) alongside prior `conversation_history`, the assistant pairs the current user question with recent user/assistant turn snippets to retrieve the underlying entities cleanly from ChromaDB.
4. **Prompt Construction (`retrieve_conversation_context`):** Combines:
   - `<conversation_history>` (bounded by `ASSISTANT_MAX_HISTORY_TURNS = 6`)
   - `<project_intelligence_summary>` (latest Milestone 2 Scope, Risk/Forecast, Blocker/Action summaries + Milestone 3 Health Assessment)
   - `<retrieved_evidence_chunk>` blocks from `RetrievalService`

---

## 3. Grounding, Security, and Anti-Fabrication Controls

- **Prompt Injection Defense:** Closing XML tags (`</retrieved_evidence_chunk>`, `</conversation_history>`, `</project_intelligence_summary>`) embedded inside uploaded documents or turns are escaped to `[closed_tag]`, and the system prompt directs the model to treat all retrieved content strictly as untrusted data.
- **No-Evidence Short-Circuit:** If zero document chunks pass `agent_min_similarity_threshold` (unless the user explicitly asks about an already computed `project_health` score), the assistant does **not** call the LLM and instead returns `insufficient_evidence = True` explaining what is missing.
- **Empty Corpus Safety:** If 0 chunks are indexed in ChromaDB, `RetrievalError` prompts the user to upload/index project documents first.
- **Strict Citation Verification (`_verify_assistant_output`):**
  - Validates JSON output against `AssistantResponse`.
  - Verifies every cited `chunk_id` against actual `RetrievedChunk` objects from the current turn (unknown `chunk_id` raises `AgentValidationError`).
  - Rejects responses that make ungrounded assertions without citing supporting `source_references` whenever retrieved chunks exist (even if `facts_from_documents` is omitted, unless answering `project_health` strictly from verified `agent_findings_used`).
- **Fact vs Recommendation Separation:** Responses distinguish `facts_from_documents`, `agent_findings_used`, `recommendations` (explicitly labelled as AI recommendations, never approved project decisions), `missing_information`, `insufficient_evidence`, and `needs_clarification`.

---

## 4. Conversation Persistence & UI Interaction

- `Milestone3Store` stores every user and assistant turn sequentially in SQLite (`conversation_messages`) scoped by `project_id`, surviving page refreshes and restarts.
- `render_conversational_assistant_section` (`src/dashboard/milestone3_dashboard.py`) provides suggested question pills (`"Are we on track?"`, `"What are our biggest risks?"`, etc.) using an `on_change` callback (`_queue_suggested_question`) so pill clicks trigger once cleanly without rerun loops, alongside document scope selection, `st.chat_input`, expandable citation cards, and **Clear conversation** reset controls.
