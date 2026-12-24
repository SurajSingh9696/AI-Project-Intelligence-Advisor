# Milestone 2 User Guide — AI Project Intelligence & Risk Advisor

This beginner-friendly guide walks you through uploading project documents and running all three Milestone 2 Project Intelligence Agents.

---

## Step 1: Configure Your LLM Provider (First-Time Setup)

Embeddings and vector search run 100% locally. To run the three Milestone 2 AI agents, configure an LLM provider in `.env.local` or `.env` (both are gitignored; never commit API keys). `.env.local` takes precedence over `.env`, while process environment variables take precedence over both:

1. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Open `.env` and configure one of the supported options:
   - **Option A — Google Gemini (default):**
     ```env
     LLM_PROVIDER=gemini
     LLM_MODEL=gemini-2.5-flash
     LLM_API_KEY=your_gemini_api_key_here
     ```
   - **Option B — OpenAI / Groq / OpenAI-Compatible API:**
     ```env
     LLM_PROVIDER=openai_compatible
     LLM_MODEL=gpt-4o-mini
     LLM_BASE_URL=https://api.openai.com/v1
     LLM_API_KEY=your_api_key_here
     ```
   - **Option C — Local Ollama (no API key needed):**
     Install Ollama, run `ollama pull llama3.2`, and set:
     ```env
     LLM_PROVIDER=ollama
     LLM_MODEL=llama3.2
     LLM_BASE_URL=http://localhost:11434
     ```

---

## Step 2: Start the Application

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run app.py
```

Open **http://localhost:8501** in your browser.

---

## Step 3: Upload and Index Project Documents

1. Under **Upload and index project documents**, upload `.pdf`, `.docx`, `.csv`, or `.txt` files (sample test files are available in `data/sample_documents/`).
2. Click **Index uploaded documents**.
3. Verify your files appear in the **Indexed documents** table and **Stored vector chunks** is greater than `0`.

---

## Step 4: Run the Three Project Intelligence Agents

Scroll down to **Project Intelligence Agents**:

1. Choose **All indexed documents** (recommended for cross-document analysis) or select a single document from **Agent analysis document scope**.
2. Open each tab and run its agent:
   - **Scope and Deliverables** -> Click **Run scope extraction** to view the project overview, primary goals, secondary objectives, deliverables, milestones (separating planned vs explicitly completed), timelines (flagging ambiguous dates), responsibilities (flagging unassigned/unknown owners), and missing information.
   - **Risk Detection and Forecasting** -> Click **Run risk & forecast analysis** to view the **Delivery outlook** (`On Track`, `At Risk`, `Delayed`, or `Insufficient Information`), documented vs inferred risks with likelihood/impact/severity ratings, AI mitigation recommendations, dependency gaps, and delivery challenges.
   - **Blockers and Action Items** -> Click **Run blocker & action extraction** to view pending/unclear decisions (separated from already resolved decisions), unresolved blockers, assigned action items, unassigned action items, and merged cross-document duplicates.

---

## Step 5: Inspect Source Evidence & Persistence

- Expand **Source evidence** under any finding to check the exact source filename, file type, page number or section/row range, chunk ID, and evidence excerpt.
- Results are saved automatically in `data/agent_results.db`. Stop and restart `streamlit run app.py` and reload the page—your previously generated findings remain available.
- Click **Refresh ...** inside any agent tab whenever you upload new documents or want to re-run analysis.

---

## Troubleshooting

- **"LLM credentials are not configured"**: Make sure `.env.local` or `.env` exists in the project root with `LLM_API_KEY` (or switch to `LLM_PROVIDER=ollama`). Restart Streamlit after editing either file.
- **"No indexed documents are available yet"**: Upload and index at least one document in Milestone 1's upload panel before running agents.
- **"Insufficient information" status**: The retrieved documents do not contain enough grounded facts for that agent. Upload richer project charters, risk trackers, or meeting notes, or lower `AGENT_MIN_SIMILARITY_THRESHOLD` in `.env` (for example, to `0.15`).
- **Rate limit / Authentication error**: Verify your API key is active and retry after a short pause if hitting free-tier request limits.
