from pathlib import Path

import numpy as np
import pytest

from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import EmbeddingError, InvalidFileError, RetrievalError
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore
from tests.conftest import build_sample_docx_bytes, build_sample_pdf_bytes


def test_embedding_service_generates_real_vectors_and_rejects_empty_inputs(
    shared_embedding_service: EmbeddingService,
) -> None:
    chunk_vectors = shared_embedding_service.embed_chunks(
        [
            "Database migration delayed due to legacy schema validation.",
            "Cloud infrastructure budget approved for Q2.",
        ]
    )
    query_vector = shared_embedding_service.embed_query("Why is the database migration delayed?")

    assert len(chunk_vectors) == 2
    assert len(chunk_vectors[0]) == len(query_vector)
    assert len(query_vector) == 384
    assert any(abs(value) > 1e-6 for value in query_vector)

    relevant_similarity = float(np.dot(chunk_vectors[0], query_vector))
    unrelated_similarity = float(np.dot(chunk_vectors[1], query_vector))
    assert relevant_similarity > unrelated_similarity

    with pytest.raises(EmbeddingError):
        shared_embedding_service.embed_chunks([])

    with pytest.raises(EmbeddingError):
        shared_embedding_service.embed_chunks(["   "])

    with pytest.raises(EmbeddingError):
        shared_embedding_service.embed_query("   ")


def test_embedding_service_reports_initialization_failure(tmp_path: Path) -> None:
    broken_service = EmbeddingService(
        model_name="invalid/non-existent-model-xyz",
        cache_dir=tmp_path,
    )

    with pytest.raises(EmbeddingError, match="Could not initialize embedding model"):
        broken_service.embed_query("Test query")


def test_ingestion_persistence_across_restart_and_similarity_retrieval(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    pdf_bytes = build_sample_pdf_bytes(
        [
            "Executive Summary: The AI Project Intelligence initiative targets risk visibility across engineering teams.",
            "Timeline Slippage Risk: Single-sign-on vendor approval is delayed by four weeks, impacting UAT start date.",
        ]
    )
    docx_bytes = build_sample_docx_bytes(
        heading="Financial Controls",
        paragraphs=["Quarterly cloud GPU spend exceeded baseline forecast by 18 percent."],
        table_rows=[
            ["Cost Item", "Variance", "Owner"],
            ["Inference Cluster", "+18%", "Finance Ops"],
        ],
    )
    csv_bytes = (
        "Risk ID,Area,Description,Severity\n"
        "R-104,Compliance,SOC2 evidence collection lacks automated audit logging,High\n"
    ).encode("utf-8")
    txt_bytes = (
        "Release Notes: Production deployment checklist requires load testing signoff.\n"
    ).encode("utf-8")

    pdf_result = pipeline.ingest_bytes("delivery_risks.pdf", pdf_bytes)
    docx_result = pipeline.ingest_bytes("financial_controls.docx", docx_bytes)
    csv_result = pipeline.ingest_bytes("compliance_register.csv", csv_bytes)
    txt_result = pipeline.ingest_bytes("release_notes.txt", txt_bytes)

    assert pdf_result.status == "indexed"
    assert docx_result.status == "indexed"
    assert csv_result.status == "indexed"
    assert txt_result.status == "indexed"

    restarted_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    restarted_retrieval = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=restarted_store,
    )

    persisted_docs = restarted_store.list_documents(uploads_dir=isolated_config.uploads_dir)
    assert len(persisted_docs) == 4
    assert {doc.file_type for doc in persisted_docs} == {"PDF", "DOCX", "CSV", "TXT"}

    search_response = restarted_retrieval.search(
        "Which vendor approval delay is affecting UAT timeline?",
        top_k=3,
        min_similarity_threshold=0.35,
    )

    assert len(search_response.retrieved_chunks) >= 1
    top_hit = search_response.retrieved_chunks[0]
    assert top_hit.file_name == "delivery_risks.pdf"
    assert top_hit.page_number == 2
    assert top_hit.source_location == "Page 2"
    assert "Single-sign-on vendor approval" in top_hit.text
    assert 0.0 <= top_hit.cosine_distance <= 2.0
    assert top_hit.similarity_score == pytest.approx(1.0 - top_hit.cosine_distance)


def test_document_scoped_filter_and_unrelated_query_threshold(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    retrieval = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    doc_one = pipeline.ingest_bytes(
        "security_plan.txt",
        b"Zero-trust network segmentation protects internal APIs from lateral intrusion.",
    )
    pipeline.ingest_bytes(
        "budget_notes.txt",
        b"Annual software license renewal requires CFO signoff in November.",
    )

    scoped = retrieval.search(
        "software license renewal",
        top_k=5,
        min_similarity_threshold=0.2,
        document_id=doc_one.document_id,
    )
    assert all(chunk.document_id == doc_one.document_id for chunk in scoped.retrieved_chunks)

    unrelated = retrieval.search(
        "classic chocolate chip cookie baking recipe with vanilla butter",
        top_k=5,
        min_similarity_threshold=0.65,
    )
    assert unrelated.retrieved_chunks == []
    assert "minimum similarity threshold" in unrelated.message


def test_duplicate_handling_reprocessing_and_deletion(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    payload = b"Sprint velocity dropped after team reorganization during quarter two."
    first_result = pipeline.ingest_bytes("sprint_notes.txt", payload)
    duplicate_result = pipeline.ingest_bytes("sprint_notes.txt", payload, reprocess=False)

    assert first_result.status == "indexed"
    assert duplicate_result.status == "skipped_duplicate"
    assert vector_store.get_total_chunk_count() == first_result.chunk_count

    reingest_result = pipeline.ingest_bytes("sprint_notes.txt", payload, reprocess=True)
    assert reingest_result.status == "reprocessed"
    assert vector_store.get_total_chunk_count() == reingest_result.chunk_count

    reprocessed = pipeline.reprocess_document(first_result.document_id)
    assert reprocessed.status == "reprocessed"
    assert vector_store.get_total_chunk_count() == reprocessed.chunk_count

    deleted_chunks = pipeline.delete_document(first_result.document_id)
    assert deleted_chunks == reprocessed.chunk_count
    assert vector_store.get_total_chunk_count() == 0
    assert pipeline.list_indexed_documents() == []


def test_ingest_file_path_indexes_local_file_and_rejects_missing(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    tmp_path: Path,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    disk_pdf_path = tmp_path / "disk_schedule.pdf"
    disk_pdf_path.write_bytes(
        build_sample_pdf_bytes(["Deployment cutover window scheduled for Friday night."])
    )
    result = pipeline.ingest_file_path(disk_pdf_path)

    assert result.status == "indexed"
    assert result.file_name == "disk_schedule.pdf"
    assert vector_store.get_total_chunk_count() == result.chunk_count

    with pytest.raises(InvalidFileError, match="does not exist"):
        pipeline.ingest_file_path(tmp_path / "nonexistent.pdf")


def test_retrieval_validation_and_empty_store_handling(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    retrieval = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    with pytest.raises(RetrievalError, match="enter a search query"):
        retrieval.search("   ")

    with pytest.raises(RetrievalError, match="between -1.0 and 1.0"):
        retrieval.search("critical risks", min_similarity_threshold=1.5)

    empty_response = retrieval.search("What are the critical risks?")
    assert empty_response.retrieved_chunks == []
    assert "No documents are indexed yet" in empty_response.message


def test_retrieval_handles_vector_store_failure_cleanly(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    pipeline.ingest_bytes("brief.txt", b"Milestone 1 verifies document retrieval.")

    retrieval = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )

    def fail_query(*args, **kwargs):
        from src.exceptions import VectorStoreError

        raise VectorStoreError("Simulated database failure")

    monkeypatch.setattr(vector_store, "query_similar", fail_query)

    with pytest.raises(RetrievalError, match="Simulated database failure"):
        retrieval.search("milestone retrieval")
