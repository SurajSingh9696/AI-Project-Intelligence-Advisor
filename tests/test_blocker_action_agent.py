from pathlib import Path
from typing import Any

import pytest

from src.agent_models import ActionItem, SourceReference
from src.agent_store import AgentResultStore
from src.agents.blocker_action_agent import (
    analyze_blockers_and_actions,
    deduplicate_action_items,
    extract_assigned_action_items,
    identify_project_blockers,
)
from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import AgentValidationError
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore
from tests.test_scope_extraction_agent import ScriptedScopeLLM, _extract_first_chunk_attrs


def test_deduplicate_action_items_merges_matching_and_keeps_distinct() -> None:
    ref_notes = SourceReference(
        document_id="doc_txt",
        file_name="sample_meeting_notes.txt",
        file_type="TXT",
        chunk_id="doc_txt_chunk_0",
        source_location="Full Text",
        source_date="2026-12-04",
        evidence_excerpt="Follow up with vendor IT team for SSO metadata XML",
    )
    ref_docx = SourceReference(
        document_id="doc_docx",
        file_name="sample_architecture_and_dependencies.docx",
        file_type="DOCX",
        chunk_id="doc_docx_chunk_0",
        source_location="Section: Architecture",
        evidence_excerpt="Priya Nair to follow up with vendor IT team for SSO metadata XML before 2026-12-10",
    )

    action_one = ActionItem(
        action_description="Follow up with vendor IT team for SSO metadata XML",
        assigned_person="Priya Nair",
        related_task="SSO Auth integration",
        due_date="2026-12-10",
        priority="High",
        status="In Progress",
        source_date="2026-12-04",
        source_documents=["sample_meeting_notes.txt"],
        source_references=[ref_notes],
    )
    action_duplicate = ActionItem(
        action_description="Follow up with vendor IT team on the SSO metadata XML",
        assigned_person="Priya Nair",
        related_task="SSO Auth integration",
        due_date=None,
        priority="Unknown",
        status="Unknown",
        source_documents=["sample_architecture_and_dependencies.docx"],
        source_references=[ref_docx],
    )
    action_different_owner = ActionItem(
        action_description="Follow up with vendor IT team for SSO metadata XML",
        assigned_person="Rohan Verma",
        related_task="SSO Auth integration",
        due_date="2026-12-11",
        priority="Medium",
        status="Pending",
        source_documents=["sample_meeting_notes.txt"],
        source_references=[ref_notes],
    )
    action_different_task = ActionItem(
        action_description="Investigate CI runner memory limit increase",
        assigned_person="Rohan Verma",
        related_task="CI stability",
        due_date=None,
        priority="Medium",
        status="Pending",
        source_documents=["sample_meeting_notes.txt"],
        source_references=[ref_notes],
    )

    deduplicated, merged_count = deduplicate_action_items(
        [action_one, action_duplicate, action_different_owner, action_different_task]
    )

    assert merged_count == 1
    assert len(deduplicated) == 3
    merged = deduplicated[0]
    assert merged.due_date == "2026-12-10"
    assert merged.priority == "High"
    assert merged.status == "In Progress"
    assert merged.source_documents == [
        "sample_architecture_and_dependencies.docx",
        "sample_meeting_notes.txt",
    ]
    assert len(merged.source_references) == 2


def test_blocker_and_action_agent_preserves_missing_fields_and_separates_decisions(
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

    pipeline.ingest_file_path(Path("data/sample_documents/sample_meeting_notes.txt"))
    pipeline.ingest_file_path(
        Path("data/sample_documents/sample_architecture_and_dependencies.docx")
    )

    def build_blocker_payload(user_prompt: str) -> dict[str, Any]:
        chunk_id, doc_id, file_name, file_type, location, page_number = _extract_first_chunk_attrs(
            user_prompt
        )
        ref = {
            "document_id": doc_id,
            "file_name": file_name,
            "file_type": file_type,
            "chunk_id": chunk_id,
            "source_location": location,
            "page_number": page_number,
            "source_date": "2026-12-04",
            "evidence_excerpt": "CI pipeline encounters out-of-memory failures",
        }
        return {
            "summary": "Two pending decisions, three unresolved blockers, and four action items extracted.",
            "pending_decisions": [
                {
                    "decision_description": "Steering committee approval for Q1 cloud GPU budget",
                    "context": "Compute budget for Q1",
                    "pending_reason": "Pending CFO cost review",
                    "related_project_area": "Infrastructure Budget",
                    "decision_status": "pending",
                    "responsible_person": None,
                    "source_document": file_name,
                    "source_references": [ref],
                }
            ],
            "resolved_decisions": [
                {
                    "decision_description": "Approved PostgreSQL 16 database schema migration on 2026-11-18",
                    "source_document": file_name,
                    "source_references": [ref],
                }
            ],
            "unresolved_blockers": [
                {
                    "blocker_title": "CI pipeline out-of-memory failures",
                    "description": "Integration test suite triggers OOM error in CI.",
                    "category": "Technical",
                    "related_task_or_milestone": "CI stability",
                    "impact": "Blocks automated verification merges.",
                    "responsible_person": "Rohan Verma",
                    "current_status": "open",
                    "source_document": file_name,
                    "source_references": [ref],
                },
                {
                    "blocker_title": "Missing external reviewer test credentials",
                    "description": "Credentials have not been provisioned yet.",
                    "category": "Missing Input",
                    "related_task_or_milestone": "External QA validation",
                    "impact": "External reviewers cannot verify staging.",
                    "responsible_person": None,
                    "current_status": "unknown",
                    "source_document": file_name,
                    "source_references": [ref],
                },
            ],
            "assigned_action_items": [
                {
                    "action_description": "Follow up with vendor IT team for SSO metadata XML",
                    "assigned_person": "Priya Nair",
                    "related_task": "SSO Auth integration",
                    "related_milestone": "M2",
                    "due_date": "2026-12-10",
                    "priority": "High",
                    "status": "In Progress",
                    "source_date": "2026-12-04",
                    "source_documents": [file_name],
                    "source_references": [ref],
                },
                {
                    "action_description": "Follow up with vendor IT team for the SSO metadata XML",
                    "assigned_person": "Priya Nair",
                    "related_task": "SSO Auth integration",
                    "related_milestone": "M2",
                    "due_date": None,
                    "priority": "Unknown",
                    "status": "Unknown",
                    "source_date": "2026-12-04",
                    "source_documents": [file_name],
                    "source_references": [ref],
                },
                {
                    "action_description": "Draft onboarding guide for external reviewers",
                    "assigned_person": None,
                    "related_task": None,
                    "related_milestone": None,
                    "due_date": None,
                    "priority": "Unknown",
                    "status": "Unknown",
                    "source_date": "2026-12-04",
                    "source_documents": [file_name],
                    "source_references": [ref],
                },
            ],
            "missing_information": ["Owner and due date missing for onboarding guide action."],
            "source_documents": [file_name],
            "status": "completed",
        }

    llm_client = ScriptedScopeLLM(build_blocker_payload)
    result, record = analyze_blockers_and_actions(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )

    assert len(result.pending_decisions) == 1
    assert len(result.resolved_decisions) == 1
    assert result.resolved_decisions[0].decision_description.startswith("Approved PostgreSQL")
    assert len(result.unresolved_blockers) == 2
    assert result.unresolved_blockers[1].responsible_person is None
    assert result.unresolved_blockers[1].current_status == "unknown"
    assert result.duplicate_actions_merged_count == 1
    assert len(result.assigned_action_items) == 2

    unassigned = result.assigned_action_items[1]
    assert unassigned.assigned_person is None
    assert unassigned.due_date is None
    assert unassigned.status == "Unassigned"
    assert record.agent_type == "blocker_action"

    blockers = identify_project_blockers(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )
    actions = extract_assigned_action_items(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )
    assert len(blockers) == 2
    assert len(actions) == 2


def test_blocker_agent_rejects_classified_completed_decision_as_pending(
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
    pipeline.ingest_bytes("notes.txt", b"Approved PostgreSQL schema migration on 2026-11-18.")

    invalid_decision_llm = ScriptedScopeLLM(
        lambda prompt: {
            "summary": "Decisions checked.",
            "pending_decisions": [
                {
                    "decision_description": "PostgreSQL schema migration",
                    "context": "Database",
                    "pending_reason": "None",
                    "related_project_area": "Data",
                    "decision_status": "completed",
                    "source_document": _extract_first_chunk_attrs(prompt)[2],
                    "source_references": [
                        {
                            "document_id": _extract_first_chunk_attrs(prompt)[1],
                            "file_name": _extract_first_chunk_attrs(prompt)[2],
                            "file_type": _extract_first_chunk_attrs(prompt)[3],
                            "chunk_id": _extract_first_chunk_attrs(prompt)[0],
                            "source_location": _extract_first_chunk_attrs(prompt)[4],
                            "evidence_excerpt": "Approved PostgreSQL",
                        }
                    ],
                }
            ],
            "status": "completed",
        }
    )

    with pytest.raises(AgentValidationError, match="schema validation"):
        analyze_blockers_and_actions(
            retrieval_service=retrieval_service,
            llm_client=invalid_decision_llm,
            agent_store=agent_store,
            config=isolated_config,
        )
