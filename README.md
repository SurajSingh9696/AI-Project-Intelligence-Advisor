# AI Project Intelligence & Risk Advisor

## Project Overview

**AI Project Intelligence & Risk Advisor** is a unified, production-structured Python and Streamlit application built across **Milestones 1, 2, 3, and 4**. It transforms unstructured project artifacts (`PDF`, `DOCX`, `CSV`, `TXT`) into an incrementally updatable RAG knowledge base with specialized project intelligence agents, automated documentation generation & export, deterministic project health scoring, a conversational RAG assistant, and an interactive Project Insights and Risk Summary Dashboard.

---

## Completed Milestones Summary

- **Milestone 1 — Document Ingestion & RAG Pipeline:** Multi-format file upload (`PDF`, `DOCX`, `CSV`, `TXT`), non-extension signature validation, location-tagged text extraction, overlapping chunking, local `BAAI/bge-small-en-v1.5` embeddings (`fastembed`), persistent ChromaDB storage, duplicate SHA-256 skipping/reprocessing/deletion, and cosine similarity retrieval.
- **Milestone 2 — Project Intelligence Agents:**
  - **Scope & Deliverable Extraction Agent** (`src/agents/scope_extraction_agent.py`)
  - **Risk Detection & Delivery Forecasting Agent** (`src/agents/risk_detection_agent.py`) with deterministic 3x3 risk matrix & rule-based outlook evaluation (`On Track`, `At Risk`, `Delayed`, `Insufficient Information`)
  - **Blocker & Action Item Identification Agent** (`src/agents/blocker_action_agent.py`) separating pending vs resolved decisions and deduplicating cross-document action items
- **Milestone 3 — Documentation Generation, Project Health, Assistant & Executive Dashboard:**
  - **Documentation Generation Agent & Multi-Format Exporter** (`src/documentation_generation/`) producing grounded **User Stories**, **Risk Registers**, and **Structured Action Item Lists** exportable as **Markdown (`.md`)**, **CSV (`.csv`)**, **Word (`.docx`)**, and **PDF (`.pdf`)**
  - **Project Health Scoring Module** (`src/health_scoring/`) deterministically evaluating **Overall Project Health (0–100)** from **Scope Clarity (40%)**, **Timeline Risk (40%)**, and **Blocker Count (20%)** with score history tracking
  - **Conversational Project Intelligence Assistant** (`src/conversational_assistant/`) providing citation-verified natural-language Q&A grounded in ChromaDB + Milestone 2 findings + health assessments with persisted SQLite conversation history
  - **Project Insights and Risk Summary Dashboard** (`src/dashboard/milestone3_dashboard.py`) unifying all deliverables into a six-tab Streamlit interface (`app.py`)
- **Milestone 4 — Executive Dashboard Completion & Incremental Document Upload:**
  - **Incremental Document Upload Workflow** (`src/ingestion_pipeline.py`, `src/vector_store.py`, `src/milestone3_store.py`, `app.py`) supporting ongoing addition of new meeting notes and updates without re-uploading prior files, SHA-256 duplicate prevention, explicit opt-in same-filename replacement, mid-batch & reprocess vector rollback protection, persistent `ingestion_events` logging, and automatic health/staleness sync
  - **Full Project Insights & Risk Summary Dashboard** (`src/dashboard/milestone3_dashboard.py`) with real ChromaDB & SQLite bindings, clear empty states, stale-corpus warning banners (`find_stale_agent_documents`), dimension health bars, severity distribution chart, deliverable/milestone/blocker/action tables, and one-click refresh controls
  - **End-to-End Verification & Demonstration Suite** (`tests/test_milestone4_incremental_and_dashboard.py`, `docs/Milestone_4_Technical_Documentation.md`, `docs/Final_Demonstration_Guide.md`, `reports/Final_Project_Completion_Report.md`)

---

## Technology Stack

| Component | Technology | Purpose |
| :--- | :--- | :--- |
| **Language** | Python 3.12 | Core ingestion, RAG, agents, scoring, exports, and testing |
| **User Interface** | Streamlit (`streamlit 1.68.0`) | Unified six-tab web workspace (`app.py`) |
| **Document Extractors** | `pypdf`, `python-docx`, `csv`, `io` | Format-specific extraction & Word export |
| **Embeddings** | `fastembed` (`BAAI/bge-small-en-v1.5`) | Local 384-dim ONNX transformer embeddings |
| **Vector Store** | `chromadb` (`PersistentClient`) | Persistent local cosine similarity search |
| **Structured LLM Client** | `httpx` (`src/llm_client.py`) | Supports Gemini, OpenAI-compatible APIs, and local Ollama |
| **Validation & Persistence** | `pydantic` & `sqlite3` | Schema enforcement & persistent SQLite intelligence store |
| **Testing** | `pytest` & `streamlit.testing.v1.AppTest` | Automated unit, cross-format, and UI tests |

---

## Project Folder Structure

```text
AI-Project-Intelligence/
├── app.py                                   # Unified 6-tab Streamlit entry point (Milestones 1, 2 & 3)
├── requirements.txt                         # Pinned runtime & test dependencies
├── .env.example                             # Environment template (no secrets)
├── .gitignore                               # Excludes .venv, .env, runtime uploads/DBs/generated docs
├── CHANGELOG.md                             # Milestone 1–4 change history
├── README.md                                # Project overview, setup, commands, and troubleshooting
├── .streamlit/
│   └── config.toml                          # Streamlit theme and telemetry settings
├── data/
│   ├── model_cache/                         # Local FastEmbed ONNX model cache
│   ├── sample_documents/                    # Synthetic cross-format corpus (PDF/DOCX/CSV/TXT)
│   ├── uploads/                             # Uploaded source files (gitignored)
│   ├── generated_documents/                 # Exported MD/CSV/DOCX/PDF reports (gitignored)
│   ├── vector_store/                        # Persistent ChromaDB storage (gitignored)
│   └── agent_results.db                     # Unified SQLite intelligence store (gitignored)
├── docs/
│   ├── rag_pipeline.md
│   ├── System_Architecture.md
│   ├── Agent_Design_Document.md
│   ├── Documentation_Generation_Agent_Design.md
│   ├── Project_Health_Scoring.md
│   ├── Conversational_Assistant_Design.md
│   ├── API_Documentation.md
│   ├── Data_Models.md
│   ├── Milestone_2_Technical_Documentation.md
│   ├── Milestone_2_User_Guide.md
│   ├── Milestone_2_Risk_Management.md
│   ├── Milestone_2_Test_Report.md
│   ├── Milestone_3_Technical_Documentation.md
│   ├── Milestone_3_Risk_Management.md
│   ├── Milestone_3_Test_Report.md
│   ├── Milestone_4_Technical_Documentation.md
│   ├── Final_Demonstration_Guide.md
│   └── Final_User_Guide.md
├── reports/
│   ├── Milestone_2_Completion_Report.md
│   ├── Milestone_2_Review_Report.md
│   ├── Milestone_3_Review_Report.md
│   ├── Integration_Test_Report.md
│   ├── Regression_Test_Report.md
│   ├── Defect_Analysis_Report.md
│   ├── Final_Project_Quality_Audit.md
│   └── Final_Project_Completion_Report.md
├── src/
│   ├── config.py                            # Centralized Milestone 1, 2 & 3 configuration
│   ├── exceptions.py                        # Domain exceptions for all pipeline layers
│   ├── models.py                            # Milestone 1 dataclasses
│   ├── document_extractor.py                # PDF, DOCX, CSV, TXT validation & extraction
│   ├── text_processor.py                    # Cleaning & overlapping chunking
│   ├── embedding_service.py                 # Local FastEmbed wrapper
│   ├── vector_store.py                      # ChromaDB persistence & cosine search
│   ├── ingestion_pipeline.py                # End-to-end document ingestion orchestration
│   ├── retrieval_service.py                 # Query validation & similarity threshold filtering
│   ├── llm_client.py                        # Multi-provider LLM HTTP JSON client
│   ├── agent_models.py                      # Pydantic v2 schemas for Milestone 2 agents
│   ├── agent_store.py                       # SQLite persistence for Milestone 2 runs
│   ├── agent_dashboard.py                   # Streamlit Milestone 2 agent views
│   ├── milestone3_models.py                 # Pydantic v2 schemas for Milestone 3 features
│   ├── milestone3_store.py                  # SQLite persistence for generated docs, health, and chat
│   ├── agents/                              # Scope, Risk & Forecasting, and Blocker & Action agents
│   ├── documentation_generation/            # User Story, Risk Register, Action List generation & export
│   ├── health_scoring/                      # Deterministic Project Health Scoring calculator
│   ├── conversational_assistant/            # Grounded Conversational RAG Q&A engine
│   └── dashboard/                           # Milestone 3 tabs & Project Insights Dashboard
└── tests/                                   # Unit, integration, benchmark, and AppTest UI suites
```

---

## Installation & Setup

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```
*(If PowerShell blocks `Activate.ps1`, run commands using `.\.venv\Scripts\python.exe` directly.)*

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

### Configure an LLM Provider
Set one provider configuration in `.env.local` or `.env` (both are gitignored; never commit API keys). `.env.local` is loaded first and takes precedence over `.env`; variables already set in the process environment take precedence over both.
- **Google Gemini (default):**
  ```env
  LLM_PROVIDER=gemini
  LLM_MODEL=gemini-2.5-flash
  LLM_API_KEY=your_gemini_api_key
  ```
- **OpenAI / OpenAI-Compatible API:**
  ```env
  LLM_PROVIDER=openai_compatible
  LLM_MODEL=gpt-4o-mini
  LLM_BASE_URL=https://api.openai.com/v1
  LLM_API_KEY=your_api_key
  ```
- **Local Ollama (offline):**
  ```env
  LLM_PROVIDER=ollama
  LLM_MODEL=llama3.2
  LLM_BASE_URL=http://localhost:11434
  ```

---

## Running the Application & Automated Tests

### Launch Web Application
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Navigate to **http://localhost:8501** and explore all six tabs:
1. **Document Upload & Knowledge Base**
2. **Project Intelligence Agents**
3. **Documentation Generation**
4. **Project Health**
5. **Conversational Assistant**
6. **Project Insights Dashboard**

For complete walkthrough and live demonstration instructions, see [docs/Final_User_Guide.md](docs/Final_User_Guide.md) and [docs/Final_Demonstration_Guide.md](docs/Final_Demonstration_Guide.md).

### Execute Automated Test Suite
```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -v
```
Verified test status: **74 passed, 0 failed** across unit, incremental E2E upload, cross-format integration, 15-question Q&A benchmark validation, rollback safety, configuration, and Streamlit `AppTest` UI suites. See [docs/Milestone_4_Technical_Documentation.md](docs/Milestone_4_Technical_Documentation.md), [docs/Milestone_3_Test_Report.md](docs/Milestone_3_Test_Report.md), and [reports/Final_Project_Completion_Report.md](reports/Final_Project_Completion_Report.md).

---

## Known Limitations & Troubleshooting

- **Live LLM Credentials:** Live execution of Milestone 2 agents, Milestone 3 documentation generation, and LLM-powered assistant replies requires a valid API key in `.env.local`, `.env`, or the process environment, or a running local Ollama instance. Deterministic **Project Health Scoring** (once M2 runs exist) and Milestone 1 vector search work completely offline.
- **Image-Only PDFs & Legacy `.doc`:** Scanned image-only PDFs without embedded text (no OCR) and legacy binary `.doc` files are unsupported (`.docx` only).

| Symptom | Cause | Resolution |
| :--- | :--- | :--- |
| `LLM credentials are not configured` | Missing API key for Gemini/OpenAI provider | Add `LLM_API_KEY` (or `GEMINI_API_KEY` / `OPENAI_API_KEY`) to `.env.local` or `.env`, then restart Streamlit; or switch `LLM_PROVIDER=ollama`. |
| `No indexed documents are available yet` | Vector store has 0 chunks | Upload and index documents under **Document Upload & Knowledge Base** first. |
| `Insufficient Data` health score | Required Milestone 2 runs haven't executed yet | Run Scope Extraction, Risk Detection, and Blocker & Action agents, then recalculate health. |
| Export missing under `data/uploads/` | Intentional separation of concerns | Look in `data/generated_documents/` or use UI download buttons (`Markdown`, `CSV`, `DOCX`, `PDF`). |
