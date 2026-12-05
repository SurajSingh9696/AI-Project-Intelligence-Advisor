# Milestone 1 Technical Overview — Document Ingestion & RAG Pipeline

This document describes the Retrieval-Augmented Generation (RAG) foundation implemented in Milestone 1 of **AI Project Intelligence & Risk Advisor**.

## Pipeline Flow

```text
Upload Document (PDF / DOCX / CSV / TXT)
    │
    ▼
1. Validation & Text Extraction (src/document_extractor.py)
    │  • Verifies file extension, non-empty size, and size limit
    │  • Validates file structure / magic bytes (not extension alone)
    │  • Extracts text into location-aware sections (Page N, Headings/Tables, CSV Rows)
    ▼
2. Text Cleaning & Chunking (src/text_processor.py)
    │  • Normalizes line endings, whitespace, and control characters
    │  • Splits sections into overlapping chunks (CHUNK_SIZE, CHUNK_OVERLAP)
    │  • Attaches document_id, file_name, file_type, page_number, chunk_index
    ▼
3. Embedding Generation (src/embedding_service.py)
    │  • Uses local ONNX model (BAAI/bge-small-en-v1.5 via fastembed)
    │  • Generates 384-dimensional normalized vectors for non-empty chunks
    ▼
4. Persistent Vector Storage (src/vector_store.py)
    │  • Stores vectors, chunk text, and metadata in ChromaDB (cosine space)
    │  • Persists to disk under data/vector_store/
    │  • Prevents duplicate indexing via SHA-256 file_hash; supports reprocessing
    ▼
5. Similarity Search & Retrieval (src/retrieval_service.py)
       • Validates non-empty user query
       • Embeds query with the same embedding model
       • Queries ChromaDB for top-k nearest vectors
       • Computes cosine similarity (1 - cosine_distance) and filters low-relevance hits
       • Returns ranked chunks with source document name, location, page, and score
```

## Stage Details and Module Responsibilities

1. **Configuration (`src/config.py`)**
   - Loads optional `.env` variables using `python-dotenv`, validates numerical bounds (`CHUNK_SIZE`, `CHUNK_OVERLAP`, `DEFAULT_TOP_K`, `MIN_SIMILARITY_THRESHOLD`, `MAX_FILE_SIZE_MB`), and sets local storage directories under `data/`.

2. **Document Extraction (`src/document_extractor.py`)**
   - **PDF (`pypdf`)**: Reads multi-page PDFs page-by-page (`Page 1`, `Page 2`, ...), detects encrypted or corrupted files, and raises a clear error if no extractable text exists (indicating a scanned/image-only PDF without OCR).
   - **DOCX (`python-docx`)**: Validates ZIP/DOCX internal structure and reads paragraphs and tables in document order while preserving section headings.
   - **CSV (`csv`)**: Decodes with encoding fallbacks, validates against malformed quoting or empty data, and transforms rows into `"Row N: Column: Value | ..."` lines grouped into row-range sections.
   - **TXT**: Detects binary payloads and decodes UTF-8, UTF-8-SIG, UTF-16, or CP1252 safely.

3. **Cleaning and Chunking (`src/text_processor.py`)**
   - Cleans text while keeping punctuation, headings, and paragraph boundaries intact.
   - Splits text into overlapping segments at paragraph, line, sentence, or word boundaries so neighboring chunks share context and every chunk maintains sequential order (`chunk_index`, `total_chunks`).

4. **Embedding Generation (`src/embedding_service.py`)**
   - Wraps `fastembed.TextEmbedding` running locally on CPU via ONNX Runtime (`BAAI/bge-small-en-v1.5`, 384 dimensions).
   - Uses `passage_embed` for document chunks and `query_embed` for search queries so both live in the same vector space without sending user documents to external APIs.

5. **Vector Storage (`src/vector_store.py`)**
   - Uses `chromadb.PersistentClient` configured with `hnsw:space = "cosine"`.
   - Deduplicates unchanged uploads by SHA-256 `file_hash`, supports deleting and replacing vectors on reprocess, and persists across application restarts.

6. **Orchestration and Retrieval (`src/ingestion_pipeline.py`, `src/retrieval_service.py`)**
   - `DocumentIngestionPipeline` coordinates extraction, deduplication, chunking, embedding, local file archiving (`data/uploads/`), and vector storage.
   - `RetrievalService` validates search queries, filters candidates below `min_similarity_threshold`, and returns `RetrievedChunk` records with ChromaDB cosine distance (`0.0` = exact match) and cosine similarity (`1.0 - cosine_distance`).

## Data Privacy & Local Persistence

- All uploaded files, extracted text chunks, embeddings, and vector database files stay locally inside the project's `data/` directory.
- No project documents or search queries are transmitted to third-party cloud LLM or embedding APIs.
- Only the open-source `BAAI/bge-small-en-v1.5` ONNX model files are downloaded from HuggingFace Hub on first initialization into `data/model_cache/` if not already cached.
