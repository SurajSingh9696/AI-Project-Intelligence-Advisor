from pathlib import Path
from typing import Any

import pytest

from src.agent_models import DeliveryChallenge, DeliveryForecast, DependencyGap, IdentifiedRisk, SourceReference
from src.agent_store import AgentResultStore
from src.agents.risk_detection_agent import (
    calculate_risk_severity,
    forecast_delivery_challenges,
    identify_project_risks,
)
from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import AgentValidationError
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore
from tests.test_scope_extraction_agent import ScriptedScopeLLM, _extract_first_chunk_attrs


def test_calculate_risk_severity_matrix() -> None:
    assert calculate_risk_severity("Low", "Low") == "Low"
    assert calculate_risk_severity("Low", "Medium") == "Low"
    assert calculate_risk_severity("Medium", "Low") == "Low"
    assert calculate_risk_severity("Medium", "Medium") == "Medium"
    assert calculate_risk_severity("High", "Low") == "Medium"
    assert calculate_risk_severity("Low", "High") == "Medium"
    assert calculate_risk_severity("High", "Medium") == "High"
    assert calculate_risk_severity("Medium", "High") == "High"
    assert calculate_risk_severity("High", "High") == "Critical"


def test_forecast_delivery_challenges_rule_outcomes() -> None:
    sample_ref = SourceReference(
        document_id="doc_sample",
        file_name="tracker.csv",
        file_type="CSV",
        chunk_id="doc_sample_chunk_0",
        source_location="Rows 1-4",
        evidence_excerpt="Milestone M2 delayed by 14 days.",
    )

    insufficient = forecast_delivery_challenges(
        schedule_risks=[],
        dependency_gaps=[],
        delivery_challenges=[],
        delivery_forecast=DeliveryForecast(
            outlook="On Track",
            rationale="No schedule facts found.",
            missing_forecast_inputs=["Deadlines", "Progress updates"],
            predicted_delivery_date="2026-12-31",
        ),
    )
    assert insufficient.outlook == "Insufficient Information"
    assert insufficient.predicted_delivery_date is None

    delayed = forecast_delivery_challenges(
        schedule_risks=[],
        dependency_gaps=[],
        delivery_challenges=[],
        delivery_forecast=DeliveryForecast(
            outlook="At Risk",
            rationale="M2 slipped by 14 days.",
            explicit_missed_or_slipped_deadlines=["M2 slipped past 2026-12-18 by 14 days"],
        ),
    )
    assert delayed.outlook == "Delayed"

    at_risk = forecast_delivery_challenges(
        schedule_risks=[
            IdentifiedRisk(
                risk_title="QA compression",
                description="Testing window could shrink.",
                category="Testing",
                origin="inferred",
                likelihood="Medium",
                impact="High",
                severity="High",
                potential_consequences="Escaped defects",
                recommended_mitigation="Parallelize regression tests",
                source_document="tracker.csv",
                source_references=[sample_ref],
            )
        ],
        dependency_gaps=[],
        delivery_challenges=[],
        delivery_forecast=DeliveryForecast(
            outlook="On Track",
            rationale="Active testing risks identified.",
            documented_progress_signals=["M1 completed on time"],
        ),
    )
    assert at_risk.outlook == "At Risk"

    on_track = forecast_delivery_challenges(
        schedule_risks=[],
        dependency_gaps=[],
        delivery_challenges=[],
        delivery_forecast=DeliveryForecast(
            outlook="At Risk",
            rationale="All milestones tracking to schedule.",
            documented_progress_signals=["M1 completed on 2026-11-25"],
        ),
    )
    assert on_track.outlook == "On Track"


def test_risk_detection_agent_enforces_severity_and_preserves_evidence(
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

    pipeline.ingest_file_path(Path("data/sample_documents/sample_risk_and_milestone_tracker.csv"))
    pipeline.ingest_file_path(
        Path("data/sample_documents/sample_architecture_and_dependencies.docx")
    )

    def build_risk_payload(user_prompt: str) -> dict[str, Any]:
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
            "evidence_excerpt": "Vendor sandbox delay pushes UAT start by two weeks",
        }
        return {
            "summary": "M2 is delayed due to vendor sandbox dependency and QA time pressure.",
            "schedule_risks": [
                {
                    "risk_title": "Vendor SSO sandbox delay",
                    "description": "External vendor SSO sandbox delay pushes UAT start by 14 days.",
                    "category": "Schedule",
                    "origin": "documented",
                    "likelihood": "High",
                    "impact": "High",
                    "severity": "Low",
                    "potential_consequences": "M2 misses planned 2026-12-18 deadline.",
                    "recommended_mitigation": "Mock OAuth provider locally for integration tests until sandbox arrives.",
                    "source_document": file_name,
                    "source_references": [ref],
                },
                {
                    "risk_title": "Compressed QA testing cycle",
                    "description": "Inferred QA compression risk before release freeze.",
                    "category": "Testing",
                    "origin": "inferred",
                    "likelihood": "Medium",
                    "impact": "High",
                    "severity": "Low",
                    "potential_consequences": "Higher defect escape rate.",
                    "recommended_mitigation": "Prioritize critical path smoke suite.",
                    "source_document": file_name,
                    "source_references": [ref],
                },
            ],
            "dependency_gaps": [
                {
                    "related_task_or_deliverable": "Load Testing Suite",
                    "dependency_description": "Staging cluster provisioning has no assigned owner.",
                    "gap_type": "unassigned_dependency",
                    "origin": "documented",
                    "potential_impact": "M3 load testing cannot begin.",
                    "responsible_person": None,
                    "recommended_next_action": "Assign infrastructure owner for staging provisioning.",
                    "source_references": [ref],
                }
            ],
            "delivery_challenges": [
                {
                    "challenge_title": "Insufficient QA window",
                    "challenge_category": "schedule_conflict",
                    "description": "Holiday release freeze narrows QA cycle.",
                    "origin": "documented",
                    "source_references": [ref],
                }
            ],
            "delivery_forecast": {
                "outlook": "On Track",
                "rationale": "M2 has a documented 14-day slip.",
                "forecast_basis_signals": ["M1 completed on 2026-11-25", "M2 delayed 14 days"],
                "explicit_missed_or_slipped_deadlines": ["M2 delayed by 14 days"],
                "documented_progress_signals": ["M1 completed"],
                "missing_forecast_inputs": ["Revised M2 target date"],
                "predicted_delivery_date": None,
            },
            "missing_information": ["Exact revised date for M2 UAT completion"],
            "source_documents": [file_name],
            "status": "completed",
        }

    llm_client = ScriptedScopeLLM(build_risk_payload)
    result, record = identify_project_risks(
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        config=isolated_config,
    )

    assert result.schedule_risks[0].origin == "documented"
    assert result.schedule_risks[0].severity == "Critical"
    assert result.schedule_risks[1].origin == "inferred"
    assert result.schedule_risks[1].severity == "High"
    assert result.delivery_forecast.outlook == "Delayed"
    assert result.dependency_gaps[0].responsible_person is None
    assert len(result.delivery_challenges) == 1
    assert record.agent_type == "risk_forecasting"
    assert record.processing_status == "completed"


def test_risk_detection_rejects_invalid_likelihood_values(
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
    pipeline.ingest_bytes("risks.txt", b"Schedule risk: API gateway dependency is behind schedule.")

    invalid_llm = ScriptedScopeLLM(
        lambda prompt: {
            "summary": "Schedule risk found.",
            "schedule_risks": [
                {
                    "risk_title": "Gateway delay",
                    "description": "Behind schedule.",
                    "category": "Schedule",
                    "origin": "documented",
                    "likelihood": "Extreme",
                    "impact": "High",
                    "potential_consequences": "Delay",
                    "recommended_mitigation": "Escalate",
                    "source_document": _extract_first_chunk_attrs(prompt)[2],
                    "source_references": [
                        {
                            "document_id": _extract_first_chunk_attrs(prompt)[1],
                            "file_name": _extract_first_chunk_attrs(prompt)[2],
                            "file_type": _extract_first_chunk_attrs(prompt)[3],
                            "chunk_id": _extract_first_chunk_attrs(prompt)[0],
                            "source_location": _extract_first_chunk_attrs(prompt)[4],
                            "evidence_excerpt": "behind schedule",
                        }
                    ],
                }
            ],
            "delivery_forecast": {
                "outlook": "At Risk",
                "rationale": "Behind schedule",
            },
            "status": "completed",
        }
    )

    with pytest.raises(AgentValidationError, match="schema validation"):
        identify_project_risks(
            retrieval_service=retrieval_service,
            llm_client=invalid_llm,
            agent_store=agent_store,
            config=isolated_config,
        )
