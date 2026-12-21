# Final Demonstration Guide — AI Project Intelligence & Risk Advisor

This script guides a live end-to-end demonstration across **Milestones 1–4**, highlighting initial ingestion, intelligence extraction, the Project Insights & Risk Summary Dashboard, Conversational Q&A, and **Incremental Document Upload**.

---

## 1. Setup & Startup Commands

Before presenting (first-time setup):
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```
Configure `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY` (or configure local `LLM_PROVIDER=ollama`) inside `.env`.

Start the web application:
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Open **http://localhost:8501**.

*(For a clean demonstration starting from an empty store, ensure previously indexed test docs are cleared via "Remove from vector store" before step 2.)*

---

## 2. Step-by-Step Live Demo Script (~5–7 Minutes)

### Stage 1: Initial Project Upload & Indexing (Milestones 1 & 4)
1. Open the **Document Upload & Knowledge Base** tab.
2. Point out the supported formats (`PDF`, `DOCX`, `CSV`, `TXT`), size limit, and local ChromaDB storage notice.
3. Upload two baseline synthetic project documents from `data/sample_documents/`:
   - `sample_project_charter.pdf`
   - `sample_architecture_and_dependencies.docx`
4. Click **Index uploaded documents**.
5. Point out the real stage progress boxes (`Reading...`, `Validating & extracting...`, `Cleaning and chunking...`, `Generating embeddings...`, `Saving vectors...`), updated **Indexed documents (`2`)** and **Stored vector chunks**, and **Incremental upload and update log**.

### Stage 2: Extract Scope, Risks, Blockers & View Initial Dashboard (Milestones 2–4)
6. Open the **Project Insights Dashboard** tab (or **Project Intelligence Agents** tab) and click **Refresh dashboard intelligence**.
7. Show how the dashboard fills dynamically from real stored outputs:
   - **Project health summary:** `Overall health`, `Category`, `Scope clarity`, `Timeline risk`, `Blocker count`, and calculated dimension progress bars.
   - **Extracted scope, deliverables, and milestone progress:** Key Deliverables table and Milestone completion status (`Unavailable` where dates/statuses aren't in docs).
   - **Risk summary:** Severity distribution bar chart (`Critical`, `High`, `Medium`, `Low`), schedule risks, AI mitigation recommendations, dependency gaps, and expandable **Supporting risk evidence**.
   - **Blocker and action summary:** Open blockers, pending decisions, action items table showing `"Unassigned"` / `"Unknown"` where owners/dates weren't stated.

### Stage 3: Query Grounded Project Intelligence via Assistant (Milestone 3)
8. Switch to the **Conversational Assistant** tab.
9. Click a suggested pill or ask: *"Who is responsible for the Security Audit Checklist?"*
10. Point out the grounded reply explicitly reporting missing ownership (never guessing), separated sections (**Documented facts**, **AI recommendations**, **Missing details**), and expandable **Source references** showing the PDF page and chunk excerpt.

### Stage 4: Demonstrate Incremental Document Upload (Milestone 4 Core)
11. Return to the **Document Upload & Knowledge Base** tab without touching or re-uploading the original PDF or DOCX files.
12. Upload the newly arriving meeting notes and tracker:
    - `sample_meeting_notes.txt`
    - `sample_risk_and_milestone_tracker.csv`
13. Verify `"Replace prior indexed version when file name matches"` remains **unchecked** (preserving all prior documents), and click **Index uploaded documents**.
14. Point out:
    - Both new files ingest cleanly (`Incrementally indexed ...`).
    - **Indexed documents** metric rises from `2` to `4` (PDF + DOCX preserved intact!).
    - **Incremental upload and update log** shows the exact timestamps and `incremental_added` actions.
    - Top workflow notice immediately informs the user that the new documents are already searchable via RAG & Assistant while agents/dashboard detect stale coverage.

### Stage 5: Verify Immediate Retrieval + Dashboard Update After Incremental Upload
15. Open **Conversational Assistant** and ask: *"What unresolved CI pipeline or SSO blockers were reported in the weekly meeting notes?"*
    - Show that the newly uploaded `sample_meeting_notes.txt` is retrieved and cited **immediately** (`Blocker B-01: CI OOM`, `Blocker B-02: Missing partner SSO metadata XML`).
16. Re-open **Project Insights Dashboard**.
    - Point out the explicit warning banner: `Knowledge base updated: sample_meeting_notes.txt, sample_risk_and_milestone_tracker.csv not yet included across all agent outputs`.
17. Click **Refresh dashboard intelligence**.
18. Show the updated dashboard:
    - Warning banner disappears cleanly (`0` stale agents).
    - **Blocker count**, **Pending blockers**, **Action items**, **Delivery outlook** (`Delayed` due to 14-day M2 delay in CSV tracker), and **Overall health score** recalculate automatically and record a new entry in **Project health** history.
19. *(Optional Finale)* Open **Documentation Generation**, generate **Risk Register**, and click **Export PDF** or **Export DOCX** to download an auditable deliverable saved separately under `data/generated_documents/`.
