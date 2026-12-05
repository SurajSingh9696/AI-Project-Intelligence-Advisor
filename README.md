# AI Project Intelligence & Risk Advisor — Milestone 1

## Project Overview

**Milestone 1** implements the document ingestion and Retrieval-Augmented Generation (RAG) foundation for the **AI Project Intelligence & Risk Advisor**. Users can upload project documents (`PDF`, `DOCX`, `CSV`, `TXT`), extract and clean text, divide content into overlapping chunks, generate local vector embeddings, persist vectors and metadata in a local ChromaDB database, and run semantic similarity searches to retrieve relevant evidence chunks with source attribution.

> **Scope Note:** This repository currently implements **Milestone 1 only** (ingestion, chunking, embedding, persistent vector storage, and similarity retrieval). Conversational LLM answers and multi-agent risk analysis belong to Milestones 2 and 3 and are intentionally not implemented here.

---

## Implemented Features (Milestone 1)

- **Multi-Format Document Upload UI (Streamlit):** Supports uploading single or multiple `PDF`, `DOCX`, `CSV`, and `TXT` files, displays allowed formats and size limits, shows real stage-by-stage processing status, and prevents duplicate indexing unless reprocessing is requested.
- **Format-Specific Extraction & Content Validation:**
  - **PDF (`pypdf`):** Extracts multi-page text while preserving page numbers; detects encrypted, corrupted, spoofed, and scanned/image-only PDFs (returning a clear message that OCR is not enabled).
  - **DOCX (`python-docx`):** Extracts paragraphs, headings, and tables in reading order while validating ZIP/DOCX internal integrity.
  - **CSV (`csv`):** Handles UTF-8/UTF-8-SIG/UTF-16/CP1252 encodings, ragged rows, and empty cells; rejects malformed quotes and binary files; converts rows into column-labeled text grouped by row ranges.
  - **TXT:** Handles common text encodings safely and rejects binary payloads masquerading as text.
- **Text Cleaning & Overlapping Chunking:** Normalizes line endings, control characters, and whitespace; splits documents at clean paragraph/sentence/word boundaries with configurable chunk size and overlap while preserving `document_id`, `file_name`, `file_type`, `page_number`, `source_location`, `chunk_index`, and `total_chunks`.
- **Local Embedding Generation (`fastembed`):** Uses `BAAI/bge-small-en-v1.5` (384-dimensional dense embeddings via ONNX Runtime) for both document passages and search queries.
- **Persistent Vector Store (`chromadb`):** Persists vectors, chunk text, and metadata locally under `data/vector_store/` using cosine distance (`hnsw:space = "cosine"`), retaining indexed documents across restarts.
- **Document Management & Deduplication:** Identifies files reliably by SHA-256 hash (`file_hash`) to avoid duplicate indexing, and allows reprocessing or removing indexed documents from the UI.
- **Similarity Search & Retrieval:** Validates queries, embeds them with the same model, retrieves top-k chunks, computes cosine similarity (`1 - cosine_distance`), filters out low-similarity noise below a configurable threshold, and clearly displays source metadata.

For a stage-by-stage technical explanation of the RAG pipeline, see [docs/rag_pipeline.md](docs/rag_pipeline.md).

---

## Technology Stack & Rationale

| Component | Technology | Why It Was Selected |
| :--- | :--- | :--- |
| **Language** | Python 3.12 | Standard ecosystem for document parsing, embeddings, vector databases, and rapid testing. |
| **User Interface** | Streamlit (`streamlit`) | Clean, beginner-friendly Python web UI ideal for interactive document upload, status tracking, and search demos without separate frontend build tooling. |
| **PDF Extraction** | `pypdf` | Lightweight, pure-Python PDF parser with reliable per-page extraction and clear error handling for encrypted or image-only PDFs. |
| **DOCX Extraction** | `python-docx` | Standard, readable Python library for extracting Word paragraphs, headings, and tables. |
| **CSV & TXT Reading** | Python `csv` & `io` | Built-in, zero-dependency control over encoding fallbacks, empty cells, and malformed CSV detection. |
| **Embedding Model** | `fastembed` (`BAAI/bge-small-en-v1.5`) | Local-first ONNX Runtime transformer model (384 dimensions). Requires no API keys, keeps project files private, and avoids heavy PyTorch GPU dependencies. |
| **Vector Database** | `chromadb` (`PersistentClient`) | Beginner-friendly, embedded persistent local vector store that saves embeddings, text, and metadata on disk across restarts with built-in cosine similarity search. |
| **Configuration** | `python-dotenv` | Loads optional settings from `.env` cleanly without hardcoding configuration or secrets in source code. |
| **Testing** | `pytest` | Simple, thorough unit and integration testing framework. |

---

## Project Folder Structure

```text
AI-Project-Intelligence/
├── app.py                        # Streamlit web application entry point
├── requirements.txt              # Python package dependencies
├── .env.example                  # Example environment configuration template
├── .gitignore                    # Excludes .venv, .env, local data, and caches
├── README.md                     # Setup, usage, testing, and troubleshooting guide
├── .streamlit/
│   └── config.toml               # Streamlit theme and browser telemetry settings
├── data/                         # Local runtime storage (gitignored)
│   ├── uploads/                  # Saved copies of uploaded documents for reprocessing
│   ├── vector_store/             # Persistent ChromaDB vector database files
│   ├── model_cache/              # Cached local FastEmbed ONNX model weights
│   └── pipeline.log              # Application log file
├── docs/
│   └── rag_pipeline.md           # Technical explanation of the RAG pipeline stages
├── reports/                      # Reserved for future project intelligence reports
├── src/
│   ├── __init__.py
│   ├── config.py                 # Environment configuration loading and validation
│   ├── exceptions.py             # Domain-specific pipeline error classes
│   ├── models.py                 # Dataclasses for sections, chunks, and search results
│   ├── document_extractor.py     # PDF, DOCX, CSV, and TXT validation & extraction
│   ├── text_processor.py         # Text cleaning and boundary-aware overlapping chunker
│   ├── embedding_service.py      # FastEmbed local embedding model wrapper
│   ├── vector_store.py           # Persistent ChromaDB storage and similarity query layer
│   ├── ingestion_pipeline.py     # End-to-end document ingestion and lifecycle orchestration
│   └── retrieval_service.py      # Query validation, search, and similarity filtering
└── tests/
    ├── conftest.py               # Shared synthetic test fixtures (PDF, DOCX, CSV, TXT)
    ├── test_extractors.py        # Tests for extraction, validation, and error cases
    ├── test_text_processor.py    # Tests for text cleaning, chunking, and overlap
    └── test_pipeline_and_retrieval.py  # End-to-end indexing, persistence, and retrieval tests
```

---

## Prerequisites

- **Python 3.10 or higher** (developed and verified on Python 3.12 on Windows)
- **pip** (included with standard Python installations)
- **Internet connection (first run only):** Required once to install Python packages and download the open-source `BAAI/bge-small-en-v1.5` ONNX model files (~67 MB) into `data/model_cache/`. Once cached, the application runs fully offline.

---

## Installation Instructions

### Windows (PowerShell or Command Prompt)

1. Open a terminal inside the project root directory (`AI-Project-Intelligence`).
2. Create a virtual environment:
   ```powershell
   python -m venv .venv
   ```
3. Activate the virtual environment:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   *(If PowerShell blocks script execution, run `.\.venv\Scripts\activate.bat` in Command Prompt or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` first.)*
4. Install dependencies:
   ```powershell
   python -m pip install -r requirements.txt
   ```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

---

## Environment Setup

The project works out of the box with default local settings. No API keys are required because embeddings run locally via FastEmbed.

To customize chunking, retrieval, or upload limits:

1. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
   *(macOS/Linux: `cp .env.example .env`)*
2. Edit `.env` as needed:
   - `EMBEDDING_MODEL_NAME` — FastEmbed model ID (default: `BAAI/bge-small-en-v1.5`)
   - `CHUNK_SIZE` — Target maximum characters per chunk (default: `800`)
   - `CHUNK_OVERLAP` — Overlapping characters between consecutive chunks (default: `150`)
   - `DEFAULT_TOP_K` — Default number of results returned per search (default: `5`)
   - `MIN_SIMILARITY_THRESHOLD` — Minimum cosine similarity (`-1.0` to `1.0`, default: `0.35`)
   - `MAX_FILE_SIZE_MB` — Maximum allowed size per uploaded file in MB (default: `25`)
   - `CHROMA_COLLECTION_NAME` — Persistent ChromaDB collection name (default: `project_documents`)

> **Privacy & Security Note:** All uploaded files, extracted text, embeddings, and ChromaDB data remain stored locally in `data/`. Documents are never sent to external cloud APIs. Never commit `.env` or personal files in `data/` to Git.

---

## Embedding Model Setup & Initialization

`src/embedding_service.py` uses `fastembed.TextEmbedding` with `BAAI/bge-small-en-v1.5` (384 dimensions).

- The model is initialized lazily when the first document is indexed or the first search query is executed.
- Model files are downloaded automatically by `fastembed` / `huggingface_hub` and stored locally inside `data/model_cache/`.
- Subsequent runs and restarts load the model directly from `data/model_cache/` without re-downloading.

---

## How to Start and Use the Application

### 1. Start the Streamlit App

With `.venv` activated:

```powershell
streamlit run app.py
```

Open the local URL displayed in the terminal (typically `http://localhost:8501`).

### 2. Upload Documents

1. In the **Upload and index project documents** panel, click **Browse files** or drag and drop `.pdf`, `.docx`, `.csv`, or `.txt` files.
2. You may select multiple files in one batch.
3. Unsupported extensions, empty (`0`-byte) files, oversized files, and disguised/corrupted files are rejected safely with descriptive error messages.

### 3. Index Documents

1. Optionally check **Reprocess if document is already indexed** if you want to overwrite an existing document's chunks and embeddings.
2. Click **Index uploaded documents**.
3. Live status steps show text extraction, cleaning & chunking, embedding generation, and persistent storage in ChromaDB.
4. Indexed documents appear in the **Indexed documents** table and remain saved in `data/vector_store/` even after closing and restarting the app.

### 4. Search and Retrieve Relevant Chunks

1. Adjust **Top-K results** and **Minimum cosine similarity** in the sidebar if desired.
2. Enter a question or keywords in **Search query** (and optionally filter by a specific source document).
3. Click **Search documents**.
4. Matching chunks appear ranked from highest similarity to lowest, displaying:
   - Source document name and file type
   - Page number (for PDFs) or source location (section, table, CSV row range)
   - Chunk sequence (`Chunk N of M`) and chunk ID
   - Cosine similarity (`1 - cosine_distance`) and ChromaDB cosine distance (`lower is closer`)
   - Retrieved chunk text

---

## How to Run Automated Tests

Run the complete test suite with `pytest`:

```powershell
python -m pytest -v
```

> **Note on Model Download During Tests:** Integration tests in `tests/test_pipeline_and_retrieval.py` exercise the real `BAAI/bge-small-en-v1.5` embedding model via `EmbeddingService` and persistent `VectorStore`. On the very first test run, `fastembed` downloads the model into `data/model_cache/` if it is not already cached.

---

## Known Limitations (Milestone 1)

- **No OCR for Scanned PDFs:** PDFs containing only scanned images without embedded text layers cannot be read and are reported with a clear user-facing error.
- **Legacy `.doc` Format Not Supported:** Only modern `.docx` Word files are supported.
- **No Answer Generation / Risk Scoring Yet:** Search returns ranked source chunks and similarity scores only; LLM synthesis and project risk reasoning belong to Milestones 2 and 3.
- **Local CPU Embedding Throughput:** Embedding large multi-hundred-page documents runs on CPU via ONNX Runtime and may take several seconds per batch.

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `streamlit` command not recognized | Virtual environment is not activated | Run `.\.venv\Scripts\Activate.ps1` or `.\.venv\Scripts\python.exe -m streamlit run app.py`. |
| First indexing or search takes 10–30 seconds | `BAAI/bge-small-en-v1.5` model is downloading into `data/model_cache/` | Wait for the one-time download to finish; subsequent runs load from cache. |
| Model initialization error offline | Model weights have not yet been cached in `data/model_cache/` | Connect to the internet once and index a sample file or run `python -m pytest` to populate the local cache. |
| `"No extractable text was found in PDF"` | Uploaded PDF is scanned / image-only | Export or OCR the PDF into a searchable text PDF before uploading. |
| `"No relevant chunks met the minimum similarity threshold"` | Query phrasing is unrelated or threshold is too strict | Lower **Minimum cosine similarity** in the sidebar (for example, to `0.20`) or refine the query. |
| Configuration error on startup | Invalid integer/float value in `.env` | Check `.env` against `.env.example` (ensure `CHUNK_OVERLAP < CHUNK_SIZE` and positive limits). |
# AI-Project-Intelligence-Advisor
