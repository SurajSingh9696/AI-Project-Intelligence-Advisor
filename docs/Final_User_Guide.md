# Final User Guide — AI Project Intelligence & Risk Advisor

Welcome to **AI Project Intelligence & Risk Advisor**, an end-to-end AI project intelligence workspace integrating Milestone 1 (Document Ingestion & RAG), Milestone 2 (Project Intelligence Agents), and Milestone 3 (Documentation Generation, Project Health Scoring, Conversational Assistant, and Unified Insights Dashboard).

---

## 1. Starting the Application

1. Activate your virtual environment (or invoke `.venv\Scripts\python.exe` directly):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   streamlit run app.py
   ```
2. Open your browser to **http://localhost:8501**.
3. For AI agents, documentation generation, and live LLM answers in the Conversational Assistant, copy `.env.example` to `.env` and add your LLM credentials (or configure local Ollama).

---

## 2. Step-by-Step Feature Walkthrough

### Tab 1: Document Upload & Knowledge Base (Milestone 1)
1. Upload one or more project files (`PDF`, `DOCX`, `CSV`, or `TXT`, such as those in `data/sample_documents/`).
2. Click **Index uploaded documents**. Files are validated, extracted with page/table/row metadata, chunked cleanly, embedded locally (`BAAI/bge-small-en-v1.5`), and stored persistently in `data/vector_store/`.
3. Duplicate files (matching SHA-256 hash) are automatically skipped unless you enable **Reprocess existing matching documents**.
4. Enter any question in **Search indexed project documents** and click **Search documents** to inspect top matching passages, similarity scores, and source metadata.

### Tab 2: Project Intelligence Agents (Milestone 2)
1. Select **All indexed documents** or choose a single file scope.
2. Run each of the three grounded intelligence tabs:
   - **Scope and Deliverables -> Run scope extraction:** Extracts project goals, secondary objectives, deliverables, milestones, timelines (flagging vague wording), responsibilities (never guessing missing owners), and missing information.
   - **Risk Detection and Forecasting -> Run risk & forecast analysis:** Identifies documented and inferred schedule risks (with deterministic 3x3 severity), dependency gaps, delivery challenges, and rule-based delivery outlook (`On Track`, `At Risk`, `Delayed`, or `Insufficient Information`).
   - **Blockers and Action Items -> Run blocker & action extraction:** Separates pending vs resolved decisions, flags unresolved blockers, and compiles deduplicated action items while explicitly marking missing owners as `Unassigned`.
3. Expand **Source evidence** on any card to verify exact document quotes, page numbers, and `chunk_id` links. All results persist in `data/agent_results.db`.

### Tab 3: Documentation Generation (Milestone 3)
1. Select the document scope (**All indexed documents** or a single file).
2. Switch across the three subtabs and click generate/regenerate:
   - **User Stories:** Creates `As a [role], I want [capability], so that [benefit].` stories with acceptance criteria and clarification badges when a user role is missing.
   - **Risk Register:** Produces a deduplicated tabular + card view distinguishing source risks, Milestone 2 agent risks, and newly inferred risks, with AI-recommended mitigations and contingencies clearly marked.
   - **Structured Action Item List:** Consolidates assigned and unassigned actions with due dates, related blockers, and multi-document evidence.
3. Under **Export generated document**, download any generated artifact cleanly as **Markdown (`.md`)**, **CSV (`.csv`)**, **Word (`.docx`)**, or **PDF (`.pdf`)** (also saved under `data/generated_documents/`).

### Tab 4: Project Health (Milestone 3)
1. Click **Recalculate project health** (or inspect automatically updated scores whenever indexed docs or Milestone 2 outputs change).
2. Review **Overall health score** (`0-100`), **Health category** (`Healthy`, `Needs Attention`, `At Risk`, `Critical`, or `Insufficient Data`), and dimension cards:
   - **Scope Clarity (40%):** Goals, objectives, deliverables, dated milestones, ownership coverage, timeline clarity, minus missing gaps.
   - **Timeline Risk (40% weight via `100 - Timeline Risk`):** Forecast outlook base risk, schedule risk severities, dependency gaps, slipped deadlines, and delayed milestones.
   - **Blocker Count (20% weight):** Deduplicated active blockers (`max(0, 100 - blockers * 15)`), excluding pending executive approvals.
3. Expand **Missing information affecting confidence** and track score evolution over time in **Project health history**.

### Tab 5: Conversational Assistant (Milestone 3)
1. Filter scope (**All indexed documents** or one specific file) or click a suggested pill such as **Are we on track?** or **What are our biggest risks?**.
2. Type follow-up questions in the chat box (e.g., *"How should we resolve that blocker?"* or *"Who is responsible for Security Audit?"*).
3. Inspect structured sections inside each assistant reply:
   - **Documented facts**
   - **Project intelligence findings used**
   - **AI recommendations (not approved decisions)**
   - **Missing or uncertain details**
   - Expandable **Source references** with exact document locations and quotes.
4. Click **Clear conversation** whenever you want to start a fresh thread (stored in SQLite across restarts).

### Tab 6: Project Insights Dashboard (Consolidated View)
View one unified executive dashboard uniting:
- **Project overview:** Goals, deliverables, milestones completed vs total, and indexed documents.
- **Project health summary:** Overall score, category, Scope Clarity, Timeline Risk, and Blocker count.
- **Risk summary & Blocker and action summary:** Active risks, delivery outlook, open blockers, pending decisions, outstanding actions, **Overdue actions**, and **Unassigned actions**.
- **Generated documentation access:** Status, timestamps, and source coverage for User Stories, Risk Register, and Action Item List.
