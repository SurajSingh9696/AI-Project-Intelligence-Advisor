import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from src.agent_store import AgentResultStore
from src.agents.blocker_action_agent import analyze_blockers_and_actions
from src.agents.risk_detection_agent import identify_project_risks
from src.agents.scope_extraction_agent import extract_project_scope
from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import (
    AgentStorageError,
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.llm_client import LLMClient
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


class CrossFormatEvidenceLLM:
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        chunks = _parse_prompt_chunks(user_prompt)
        by_type = {chunk["file_type"]: chunk for chunk in chunks}
        refs = [
            {
                "document_id": chunk["document_id"],
                "file_name": chunk["file_name"],
                "file_type": chunk["file_type"],
                "chunk_id": chunk["chunk_id"],
                "source_location": chunk["source_location"],
                "page_number": chunk["page_number"],
                "evidence_excerpt": chunk["text"][:120],
            }
            for chunk in by_type.values()
        ]
        primary_ref = refs[0]

        if "Scope and Deliverable Extraction Agent" in system_prompt:
            return {
                "project_overview": "Cross-format Atlas Portal Modernization scope extracted from PDF, DOCX, CSV, and TXT.",
                "project_goals": [
                    {
                        "title": "Unified customer onboarding portal",
                        "description": "Centralize onboarding approvals and audit readiness.",
                        "goal_type": "primary_goal",
                        "origin": "documented",
                        "source_references": [by_type.get("PDF", primary_ref) and refs[0]],
                    }
                ],
                "objectives": [],
                "deliverables": [
                    {
                        "name": "Enterprise SSO OAuth Gateway",
                        "category": "software_module",
                        "description": "Authentication gateway integrating vendor SSO.",
                        "source_document": primary_ref["file_name"],
                        "source_references": refs,
                    }
                ],
                "milestones": [
                    {
                        "milestone_name": "M1",
                        "objective": "RAG Ingestion Foundation",
                        "planned_activities": ["Ingestion", "Vector search"],
                        "start_date": "2026-11-01",
                        "end_date": "2026-11-25",
                        "completion_status": "completed",
                        "is_explicitly_completed": True,
                        "source_references": refs,
                    }
                ],
                "timelines": [],
                "responsibilities": [],
                "missing_information": ["Security Audit Checklist owner is unassigned."],
                "source_documents": [ref["file_name"] for ref in refs],
                "supporting_evidence": refs,
                "status": "completed",
            }

        if "Risk Detection and Delivery Forecasting Agent" in system_prompt:
            return {
                "summary": "Cross-format schedule and dependency risk evaluation.",
                "schedule_risks": [
                    {
                        "risk_title": "Vendor SSO sandbox delay",
                        "description": "M2 delayed 14 days waiting on vendor sandbox.",
                        "category": "Schedule",
                        "origin": "documented",
                        "likelihood": "High",
                        "impact": "High",
                        "severity": "Critical",
                        "potential_consequences": "UAT slips past 2026-12-18.",
                        "recommended_mitigation": "Use stub SSO identity provider for QA.",
                        "source_document": primary_ref["file_name"],
                        "source_references": refs,
                    }
                ],
                "dependency_gaps": [],
                "delivery_challenges": [],
                "delivery_forecast": {
                    "outlook": "Delayed",
                    "rationale": "M2 slipped by 14 days.",
                    "explicit_missed_or_slipped_deadlines": ["M2 delayed 14 days"],
                    "documented_progress_signals": ["M1 completed"],
                    "missing_forecast_inputs": [],
                    "predicted_delivery_date": None,
                },
                "missing_information": [],
                "source_documents": [ref["file_name"] for ref in refs],
                "status": "completed",
            }

        return {
            "summary": "Cross-format pending decisions, blockers, and actions extracted.",
            "pending_decisions": [
                {
                    "decision_description": "Q1 cloud GPU budget approval",
                    "context": "Steering committee review",
                    "pending_reason": "Pending CFO review",
                    "related_project_area": "Budget",
                    "decision_status": "pending",
                    "source_document": primary_ref["file_name"],
                    "source_references": refs,
                }
            ],
            "resolved_decisions": [],
            "unresolved_blockers": [
                {
                    "blocker_title": "CI pipeline OOM error",
                    "description": "Integration suite fails with out-of-memory error.",
                    "category": "Technical",
                    "related_task_or_milestone": "CI stability",
                    "impact": "Blocks test runs",
                    "responsible_person": "Rohan Verma",
                    "current_status": "open",
                    "source_document": primary_ref["file_name"],
                    "source_references": refs,
                }
            ],
            "assigned_action_items": [
                {
                    "action_description": "Follow up with vendor IT team for SSO metadata XML",
                    "assigned_person": "Priya Nair",
                    "related_task": "SSO Auth integration",
                    "due_date": "2026-12-10",
                    "priority": "High",
                    "status": "In Progress",
                    "source_date": "2026-12-04",
                    "source_documents": [ref["file_name"] for ref in refs],
                    "source_references": refs,
                }
            ],
            "missing_information": [],
            "source_documents": [ref["file_name"] for ref in refs],
            "status": "completed",
        }


def test_full_cross_format_end_to_end_pipeline_and_sqlite_persistence(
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

    sample_dir = Path("data/sample_documents")
    for sample_file in sorted(sample_dir.iterdir()):
        ingestion_result = pipeline.ingest_file_path(sample_file)
        assert ingestion_result.status == "indexed"

    llm_client = CrossFormatEvidenceLLM()

    scope_result, _ = extract_project_scope(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )
    risk_result, _ = identify_project_risks(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )
    blocker_result, _ = analyze_blockers_and_actions(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )

    assert len(scope_result.source_documents) == 4
    assert len(risk_result.source_documents) == 4
    assert len(blocker_result.source_documents) == 4

    extract_project_scope(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )

    restarted_store = AgentResultStore(isolated_config.agent_results_db_path)
    all_runs = restarted_store.list_runs()
    assert len(all_runs) == 3

    latest_scope = restarted_store.get_latest_run("scope_extraction")
    latest_risk = restarted_store.get_latest_run("risk_forecasting")
    latest_blocker = restarted_store.get_latest_run("blocker_action")
    assert latest_scope is not None and latest_scope.processing_status == "completed"
    assert latest_risk is not None and latest_risk.processing_status == "completed"
    assert latest_blocker is not None and latest_blocker.processing_status == "completed"

    doc_runs = restarted_store.get_runs_for_document(latest_scope.source_document_ids[0])
    assert len(doc_runs) >= 1


def test_llm_client_error_handling_for_auth_rate_limit_timeout_and_invalid_json(
    isolated_config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    missing_key_client = LLMClient(config=isolated_config)
    with pytest.raises(LLMConfigurationError, match="No API key found"):
        missing_key_client.generate_json("sys", "usr")

    monkeypatch.setenv("LLM_API_KEY", "dummy-test-token")

    def build_client_with_status(status_code: int, body: Any) -> LLMClient:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(status_code=status_code, json=body)
        )
        return LLMClient(config=isolated_config, http_client=httpx.Client(transport=transport))

    with pytest.raises(LLMAuthenticationError, match="Authentication failed"):
        build_client_with_status(401, {"error": "unauthorized"}).generate_json("sys", "usr")

    with pytest.raises(LLMRateLimitError, match="Rate limit exceeded"):
        build_client_with_status(429, {"error": "too many requests"}).generate_json("sys", "usr")

    with pytest.raises(LLMProviderError, match="HTTP 503"):
        build_client_with_status(503, {"error": "unavailable"}).generate_json("sys", "usr")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_client = LLMClient(
        config=isolated_config,
        http_client=httpx.Client(transport=httpx.MockTransport(timeout_handler)),
    )
    with pytest.raises(LLMTimeoutError, match="timed out"):
        timeout_client.generate_json("sys", "usr")

    bad_json_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            status_code=200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "This is not valid JSON output"}]}}
                ]
            },
        )
    )
    bad_json_client = LLMClient(
        config=isolated_config,
        http_client=httpx.Client(transport=bad_json_transport),
    )
    with pytest.raises(LLMResponseError, match="not valid JSON"):
        bad_json_client.generate_json("sys", "usr")

    fenced_json_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            status_code=200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": '```json\n{"status": "ok"}\n```'}
                            ]
                        }
                    }
                ]
            },
        )
    )
    fenced_client = LLMClient(
        config=isolated_config,
        http_client=httpx.Client(transport=fenced_json_transport),
    )
    assert fenced_client.generate_json("sys", "usr") == {"status": "ok"}

    openai_cfg = AppConfig(
        app_name=isolated_config.app_name,
        project_root=isolated_config.project_root,
        uploads_dir=isolated_config.uploads_dir,
        vector_store_dir=isolated_config.vector_store_dir,
        model_cache_dir=isolated_config.model_cache_dir,
        agent_results_db_path=isolated_config.agent_results_db_path,
        collection_name=isolated_config.collection_name,
        embedding_model_name=isolated_config.embedding_model_name,
        chunk_size=isolated_config.chunk_size,
        chunk_overlap=isolated_config.chunk_overlap,
        default_top_k=isolated_config.default_top_k,
        min_similarity_threshold=isolated_config.min_similarity_threshold,
        max_file_size_mb=isolated_config.max_file_size_mb,
        log_level=isolated_config.log_level,
        llm_provider="openai_compatible",
        llm_model="gpt-4o-mini",
        llm_base_url="https://api.example.invalid/v1",
    )
    openai_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            status_code=200,
            json={"choices": [{"message": {"content": json.dumps({"ok": True})}}]},
        )
    )
    openai_client = LLMClient(
        config=openai_cfg,
        http_client=httpx.Client(transport=openai_transport),
    )
    assert openai_client.generate_json("sys", "usr") == {"ok": True}


def test_agent_store_handles_corrupted_database_cleanly(tmp_path: Path) -> None:
    corrupt_db = tmp_path / "corrupt_agent_results.db"
    corrupt_db.write_text("not-a-sqlite-database", encoding="utf-8")

    with pytest.raises(AgentStorageError, match="Could not initialize"):
        AgentResultStore(corrupt_db)
