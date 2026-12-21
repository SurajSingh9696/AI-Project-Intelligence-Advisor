import sqlite3
from pathlib import Path
from typing import Any

import pytest

from src.agent_store import AgentResultStore
from src.agents.blocker_action_agent import analyze_blockers_and_actions
from src.agents.risk_detection_agent import identify_project_risks
from src.agents.scope_extraction_agent import extract_project_scope
from src.config import AppConfig
from src.conversational_assistant.assistant import answer_project_question
from src.embedding_service import EmbeddingService
from src.exceptions import AgentStorageError, EmbeddingError, VectorStoreError
from src.health_scoring.health_calculator import (
    find_stale_agent_documents,
    refresh_project_health,
)
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.milestone3_models import IngestionEventRecord
from src.milestone3_store import Milestone3Store
from src.models import DocumentChunk
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore


def _parse_prompt_chunks(user_prompt: str) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    prefix = "<retrieved_evidence_chunk "
    cursor = 0
    while True:
        start = user_prompt.find(prefix, cursor)
        if start == -1:
            break
        tag_end = user_prompt.index(">", start)
        attrs_raw = user_prompt[start + len(prefix) : tag_end]
        attrs: dict[str, str] = {}
        for key in (
            "chunk_id",
            "document_id",
            "file_name",
            "file_type",
            "source_location",
            "page_number",
        ):
            token = f'{key}="'
            token_pos = attrs_raw.find(token)
            if token_pos != -1:
                val_start = token_pos + len(token)
                val_end = attrs_raw.index('"', val_start)
                attrs[key] = attrs_raw[val_start:val_end]
        close_tag = "</retrieved_evidence_chunk>"
        body_end = user_prompt.index(close_tag, tag_end)
        attrs["text"] = user_prompt[tag_end + 1 : body_end].strip()
        chunks.append(
            {
                "chunk_id": attrs["chunk_id"],
                "document_id": attrs["document_id"],
                "file_name": attrs["file_name"],
                "file_type": attrs["file_type"],
                "source_location": attrs["source_location"],
                "page_number": (
                    int(attrs["page_number"])
                    if attrs.get("page_number", "none") != "none"
                    else None
                ),
                "text": attrs["text"],
            }
        )
        cursor = body_end + len(close_tag)
    return chunks


def _make_ref(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "document_id": chunk["document_id"],
        "file_name": chunk["file_name"],
        "file_type": chunk["file_type"],
        "chunk_id": chunk["chunk_id"],
        "source_location": chunk["source_location"],
        "page_number": chunk["page_number"],
        "evidence_excerpt": chunk["text"][:140],
    }


class IncrementalAwareStubLLM:
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        chunks = _parse_prompt_chunks(user_prompt)
        by_type = {chunk["file_type"]: chunk for chunk in chunks}
        refs = [_make_ref(chunk) for chunk in by_type.values()]
        primary = chunks[0]
        txt_chunk = by_type.get("TXT") or by_type.get("txt")
        csv_chunk = by_type.get("CSV") or by_type.get("csv")
        doc_names = [chunk["file_name"] for chunk in by_type.values()]

        if "Scope and Deliverable Extraction Agent" in system_prompt:
            return {
                "project_overview": f"Scope across {', '.join(doc_names)}.",
                "project_goals": [
                    {
                        "title": "Unified onboarding portal",
                        "description": "Reduce onboarding delays.",
                        "goal_type": "primary_goal",
                        "origin": "documented",
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "objectives": [],
                "deliverables": [
                    {
                        "name": "RAG Search Module",
                        "category": "software_module",
                        "description": "Indexed project retrieval engine.",
                        "source_document": primary["file_name"],
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "milestones": [
                    {
                        "milestone_name": "M1",
                        "objective": "RAG foundation",
                        "start_date": "2026-11-01",
                        "end_date": "2026-11-25",
                        "completion_status": "completed",
                        "is_explicitly_completed": True,
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "timelines": [
                    {
                        "event_or_deadline": "M2 completion target",
                        "timeline_type": "milestone_deadline",
                        "date_or_duration_text": "2026-12-18",
                        "is_ambiguous": False,
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "responsibilities": [
                    {
                        "owner": "Priya Nair",
                        "assigned_item": "SSO Service",
                        "role_or_responsibility": "Backend owner",
                        "ownership_status": "explicitly_assigned",
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "missing_information": [],
                "source_documents": doc_names,
                "supporting_evidence": refs,
                "status": "completed",
            }

        if "Risk Detection and Delivery Forecasting Agent" in system_prompt:
            has_csv_delay = csv_chunk is not None
            return {
                "summary": "Incremental risk assessment.",
                "schedule_risks": [
                    {
                        "risk_title": (
                            "Vendor SSO sandbox delay pushes UAT 14 days"
                            if has_csv_delay
                            else "Staging readiness pending"
                        ),
                        "description": (
                            "Tracker reports 14 delay days on M2."
                            if has_csv_delay
                            else "Architecture gateway awaits external credentials."
                        ),
                        "category": "Dependency" if has_csv_delay else "Schedule",
                        "origin": "documented",
                        "likelihood": "High" if has_csv_delay else "Medium",
                        "impact": "High" if has_csv_delay else "Low",
                        "severity": "High" if has_csv_delay else "Medium",
                        "potential_consequences": "Schedule compression risk.",
                        "recommended_mitigation": "Escalate sandbox access.",
                        "source_document": (csv_chunk or primary)["file_name"],
                        "source_references": [_make_ref(csv_chunk or primary)],
                    }
                ],
                "dependency_gaps": [],
                "delivery_challenges": [],
                "delivery_forecast": {
                    "outlook": "Delayed" if has_csv_delay else "On Track",
                    "rationale": "Grounded in latest indexed corpus.",
                    "explicit_missed_or_slipped_deadlines": (
                        ["M2 delayed 14 days"] if has_csv_delay else []
                    ),
                    "documented_progress_signals": ["M1 completed"],
                    "missing_forecast_inputs": [],
                },
                "missing_information": [],
                "source_documents": doc_names,
                "status": "completed",
            }

        if "Blocker and Action Item Identification Agent" in system_prompt:
            blockers = []
            if txt_chunk is not None:
                blockers.append(
                    {
                        "blocker_title": "CI pipeline OOM failures",
                        "description": "Integration suite fails on CI memory limit.",
                        "category": "Technical",
                        "related_task_or_milestone": "CI stability",
                        "impact": "Blocks integration checks.",
                        "responsible_person": "Rohan Verma",
                        "current_status": "open",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_ref(txt_chunk)],
                    }
                )
            return {
                "summary": f"Analyzed blockers across {', '.join(doc_names)}.",
                "pending_decisions": [],
                "resolved_decisions": [],
                "unresolved_blockers": blockers,
                "assigned_action_items": [
                    {
                        "action_description": "Follow up on SSO metadata XML",
                        "assigned_person": "Priya Nair",
                        "related_task": "SSO Auth",
                        "related_milestone": "M2",
                        "due_date": "2026-12-10",
                        "priority": "High",
                        "status": "In Progress",
                        "source_documents": [primary["file_name"]],
                        "source_references": [_make_ref(primary)],
                    }
                ],
                "missing_information": [],
                "source_documents": doc_names,
                "status": "completed",
            }

        target_chunk = txt_chunk or primary
        return {
            "answer": (
                f"Retrieved evidence from {target_chunk['file_name']}: "
                f"{target_chunk['text'][:180]}"
            ),
            "intent": "general_project_query",
            "facts_from_documents": [target_chunk["text"][:160]],
            "agent_findings_used": [],
            "recommendations": [],
            "missing_information": [],
            "source_references": [_make_ref(target_chunk)],
            "insufficient_evidence": False,
            "needs_clarification": False,
        }


def test_incremental_upload_updates_kb_preserves_prior_and_assistant_retrieves_new_facts(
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
    retrieval_service = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    agent_store = AgentResultStore(isolated_config.agent_results_db_path)
    m3_store = Milestone3Store(isolated_config.agent_results_db_path)
    llm = IncrementalAwareStubLLM()

    pdf_ingest = pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))
    docx_ingest = pipeline.ingest_file_path(
        Path("data/sample_documents/sample_architecture_and_dependencies.docx")
    )
    assert pdf_ingest.status == "indexed"
    assert pdf_ingest.is_incremental is False
    assert docx_ingest.status == "indexed"
    assert docx_ingest.is_incremental is True

    extract_project_scope(retrieval_service, llm, agent_store, isolated_config)
    identify_project_risks(retrieval_service, llm, agent_store, isolated_config)
    analyze_blockers_and_actions(retrieval_service, llm, agent_store, isolated_config)
    initial_health = refresh_project_health(vector_store, agent_store, m3_store, isolated_config)
    assert initial_health.blocker_count == 0
    assert initial_health.overall_health_score is not None

    initial_docs = vector_store.list_documents(uploads_dir=isolated_config.uploads_dir)
    assert len(initial_docs) == 2
    assert find_stale_agent_documents(initial_docs, agent_store) == {}

    duplicate_pdf = pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))
    assert duplicate_pdf.status == "skipped_duplicate"

    txt_ingest = pipeline.ingest_file_path(Path("data/sample_documents/sample_meeting_notes.txt"))
    csv_ingest = pipeline.ingest_file_path(
        Path("data/sample_documents/sample_risk_and_milestone_tracker.csv")
    )
    assert txt_ingest.status == "indexed" and txt_ingest.is_incremental is True
    assert csv_ingest.status == "indexed" and csv_ingest.is_incremental is True

    updated_docs = vector_store.list_documents(uploads_dir=isolated_config.uploads_dir)
    assert len(updated_docs) == 4
    updated_ids = {doc.document_id for doc in updated_docs}
    assert pdf_ingest.document_id in updated_ids
    assert docx_ingest.document_id in updated_ids

    stale_map = find_stale_agent_documents(updated_docs, agent_store)
    assert len(stale_map) == 3
    for missing_names in stale_map.values():
        assert "sample_meeting_notes.txt" in missing_names
        assert "sample_risk_and_milestone_tracker.csv" in missing_names

    new_search = retrieval_service.search("CI pipeline out-of-memory failures", top_k=5)
    assert any(
        chunk.file_name == "sample_meeting_notes.txt"
        for chunk in new_search.retrieved_chunks
    )

    assistant_reply, _ = answer_project_question(
        user_question="What CI pipeline out-of-memory blocker was added in meeting notes?",
        retrieval_service=retrieval_service,
        llm_client=llm,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert any(
        ref.file_name == "sample_meeting_notes.txt"
        for ref in assistant_reply.source_references
    )

    extract_project_scope(retrieval_service, llm, agent_store, isolated_config)
    identify_project_risks(retrieval_service, llm, agent_store, isolated_config)
    analyze_blockers_and_actions(retrieval_service, llm, agent_store, isolated_config)
    refreshed_health = refresh_project_health(vector_store, agent_store, m3_store, isolated_config)

    assert find_stale_agent_documents(updated_docs, agent_store) == {}
    assert refreshed_health.blocker_count == 1
    assert refreshed_health.overall_health_score < initial_health.overall_health_score

    restarted_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    restarted_m3 = Milestone3Store(isolated_config.agent_results_db_path)
    assert len(restarted_store.list_documents(uploads_dir=isolated_config.uploads_dir)) == 4
    assert len(restarted_m3.list_health_history()) == 2


def test_incremental_same_filename_version_policy_and_partial_failure_rollback(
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

    v1 = pipeline.ingest_bytes(
        "weekly_sync.txt",
        b"Weekly Sync v1: Scope finalized on 2026-11-20 with all baseline checks passing.",
    )
    assert v1.status == "indexed" and v1.is_incremental is False

    v2 = pipeline.ingest_bytes(
        "weekly_sync.txt",
        b"Weekly Sync v2: Payment gateway QA slipped three days due to test certificate expiry.",
        replace_same_filename=False,
    )
    assert v2.status == "indexed"
    assert v2.is_incremental is True
    assert v2.replaced_document_id is None
    assert len(vector_store.list_documents(uploads_dir=isolated_config.uploads_dir)) == 2

    v3 = pipeline.ingest_bytes(
        "weekly_sync.txt",
        b"Weekly Sync v3: Test certificate renewed and regression testing back on schedule.",
        replace_same_filename=True,
    )
    assert v3.replaced_document_id is not None
    docs_after_replace = vector_store.list_documents(uploads_dir=isolated_config.uploads_dir)
    assert len(docs_after_replace) == 1
    assert docs_after_replace[0].document_id == v3.document_id

    count_before_reprocess_fail = vector_store.get_total_chunk_count()
    original_embed_chunks = shared_embedding_service.embed_chunks

    def _fail_embed(_chunks: list[str]) -> list[list[float]]:
        raise EmbeddingError("Simulated embedding outage during reprocess.")

    monkeypatch.setattr(shared_embedding_service, "embed_chunks", _fail_embed)
    with pytest.raises(EmbeddingError):
        pipeline.ingest_bytes(
            "weekly_sync.txt",
            b"Weekly Sync v3: Test certificate renewed and regression testing back on schedule.",
            reprocess=True,
        )
    monkeypatch.setattr(shared_embedding_service, "embed_chunks", original_embed_chunks)
    assert vector_store.get_total_chunk_count() == count_before_reprocess_fail

    original_add_chunks = vector_store.add_chunks

    def _fail_add_chunks(_chunks: list[DocumentChunk], _embeddings: list[list[float]]) -> None:
        raise VectorStoreError("Simulated vector write outage during reprocess.")

    monkeypatch.setattr(vector_store, "add_chunks", _fail_add_chunks)
    with pytest.raises(VectorStoreError):
        pipeline.ingest_bytes(
            "weekly_sync.txt",
            b"Weekly Sync v3: Test certificate renewed and regression testing back on schedule.",
            reprocess=True,
        )
    monkeypatch.setattr(vector_store, "add_chunks", original_add_chunks)
    assert vector_store.get_total_chunk_count() == count_before_reprocess_fail
    assert len(vector_store.list_documents(uploads_dir=isolated_config.uploads_dir)) == 1

    large_chunks = [
        DocumentChunk(
            chunk_id=f"doc_rollback_chunk_{idx}",
            document_id="doc_rollback",
            file_name="large.txt",
            file_type="TXT",
            file_hash="rollhash",
            file_size_bytes=5000,
            uploaded_at="2026-12-14T00:00:00+00:00",
            chunk_index=idx,
            total_chunks=120,
            source_location="Full Text",
            page_number=None,
            text=f"Sample chunk line {idx}",
        )
        for idx in range(120)
    ]
    embeddings = [[0.1, 0.2, 0.3] for _ in range(120)]
    original_upsert = vector_store._collection.upsert
    call_counter = {"count": 0}

    def _fail_second_batch(**kwargs: Any) -> Any:
        call_counter["count"] += 1
        if call_counter["count"] == 2:
            raise RuntimeError("Simulated mid-batch ChromaDB write failure.")
        return original_upsert(**kwargs)

    monkeypatch.setattr(vector_store._collection, "upsert", _fail_second_batch)
    with pytest.raises(VectorStoreError):
        vector_store.add_chunks(large_chunks, embeddings)
    assert vector_store.get_total_chunk_count() == count_before_reprocess_fail


def test_ingestion_events_sqlite_persistence_and_corruption_guard(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "events.db"
    m3_store = Milestone3Store(db_path)

    m3_store.record_ingestion_event(
        IngestionEventRecord(
            event_id="evt_1",
            document_id="doc_a",
            file_name="charter.pdf",
            file_type="PDF",
            chunk_count=4,
            action="indexed",
            detail_message="Indexed charter.pdf into 4 chunk(s).",
            recorded_at="2026-12-14T00:00:01+00:00",
        )
    )
    m3_store.record_ingestion_event(
        IngestionEventRecord(
            event_id="evt_2",
            document_id="doc_b",
            file_name="sync.txt",
            file_type="TXT",
            chunk_count=2,
            action="incremental_added",
            detail_message="Incrementally indexed sync.txt into 2 chunk(s).",
            recorded_at="2026-12-14T00:00:02+00:00",
        )
    )

    reopened_store = Milestone3Store(db_path)
    events = reopened_store.list_ingestion_events()
    assert len(events) == 2
    assert events[0].file_name == "sync.txt" and events[0].action == "incremental_added"
    assert events[1].file_name == "charter.pdf" and events[1].action == "indexed"

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO ingestion_events VALUES ('bad_evt', 'default_project', 'd1', 'x.txt', 'TXT', 1, 'bad_action', 'msg', '2026-12-14T00:00:03+00:00')"
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(AgentStorageError, match="corrupted"):
        reopened_store.list_ingestion_events()
