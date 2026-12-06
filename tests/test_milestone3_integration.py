import io
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest
from docx import Document as DocxDocument
from pypdf import PdfReader

from src.agent_store import AgentResultStore
from src.agents.blocker_action_agent import analyze_blockers_and_actions
from src.agents.risk_detection_agent import identify_project_risks
from src.agents.scope_extraction_agent import extract_project_scope
from src.config import AppConfig
from src.conversational_assistant.assistant import answer_project_question
from src.documentation_generation.doc_exporter import export_generated_document
from src.documentation_generation.doc_generator import (
    generate_action_item_list,
    generate_project_risk_register,
    generate_user_stories,
)
from src.embedding_service import EmbeddingService
from src.exceptions import AgentStorageError, AssistantError, DocumentationGenerationError
from src.health_scoring.health_calculator import refresh_project_health
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.llm_client import LLMClient
from src.milestone3_models import ConversationTurn
from src.milestone3_store import Milestone3Store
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


def _pick_chunk_by_type(chunks: list[dict[str, Any]], file_type: str) -> dict[str, Any]:
    for chunk in chunks:
        if chunk["file_type"] == file_type:
            return chunk
    return chunks[0]


def _make_source_ref(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "document_id": chunk["document_id"],
        "file_name": chunk["file_name"],
        "file_type": chunk["file_type"],
        "chunk_id": chunk["chunk_id"],
        "source_location": chunk["source_location"],
        "page_number": chunk["page_number"],
        "evidence_excerpt": chunk["text"][:140],
    }


class UnifiedMilestone3LLM:
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        chunks = _parse_prompt_chunks(user_prompt)
        by_type = {chunk["file_type"]: chunk for chunk in chunks}
        all_refs = [_make_source_ref(chunk) for chunk in by_type.values()]
        pdf_chunk = _pick_chunk_by_type(chunks, "pdf")
        docx_chunk = _pick_chunk_by_type(chunks, "docx")
        csv_chunk = _pick_chunk_by_type(chunks, "csv")
        txt_chunk = _pick_chunk_by_type(chunks, "txt")
        doc_names = [chunk["file_name"] for chunk in by_type.values()]

        if "Scope and Deliverable Extraction Agent" in system_prompt:
            return {
                "project_overview": "Atlas Portal Modernization unifies customer onboarding, compliance tracking, and SSO authentication.",
                "project_goals": [
                    {
                        "title": "Unified customer onboarding portal",
                        "description": "Cut onboarding turnaround time by 40 percent and maintain audit traceability.",
                        "goal_type": "primary_goal",
                        "origin": "documented",
                        "source_references": [_make_source_ref(pdf_chunk)],
                    }
                ],
                "objectives": [
                    {
                        "title": "Automated milestone visibility",
                        "description": "Provide milestone visibility for delivery managers.",
                        "goal_type": "secondary_objective",
                        "origin": "documented",
                        "source_references": [_make_source_ref(pdf_chunk)],
                    }
                ],
                "deliverables": [
                    {
                        "name": "Document Ingestion and RAG Search Module",
                        "category": "software_module",
                        "description": "Indexed ChromaDB semantic retrieval engine.",
                        "source_document": pdf_chunk["file_name"],
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                    {
                        "name": "Enterprise SSO OAuth Gateway",
                        "category": "software_module",
                        "description": "Enterprise OAuth authentication dependent on vendor metadata XML.",
                        "source_document": docx_chunk["file_name"],
                        "source_references": [_make_source_ref(docx_chunk)],
                    },
                    {
                        "name": "Security Audit Checklist",
                        "category": "document_or_report",
                        "description": "Audit readiness compliance checklist.",
                        "source_document": pdf_chunk["file_name"],
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                ],
                "milestones": [
                    {
                        "milestone_name": "M1: RAG Ingestion Foundation",
                        "objective": "Establish document indexing and RAG retrieval.",
                        "planned_activities": ["Extraction", "Vector storage"],
                        "start_date": "2026-11-01",
                        "end_date": "2026-11-25",
                        "completion_status": "completed",
                        "is_explicitly_completed": True,
                        "source_references": [_make_source_ref(csv_chunk)],
                    },
                    {
                        "milestone_name": "M2: SSO Auth and Agent Integration",
                        "objective": "Integrate vendor SSO gateway and agents.",
                        "planned_activities": ["SSO OAuth Gateway"],
                        "start_date": "2026-11-26",
                        "end_date": "2026-12-18",
                        "completion_status": "delayed",
                        "is_explicitly_completed": False,
                        "source_references": [_make_source_ref(csv_chunk)],
                    },
                ],
                "timelines": [
                    {
                        "event_or_deadline": "Milestone M2 planned completion",
                        "timeline_type": "milestone_deadline",
                        "date_or_duration_text": "2026-12-18",
                        "is_ambiguous": False,
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                    {
                        "event_or_deadline": "Staging environment cutover",
                        "timeline_type": "schedule_constraint",
                        "date_or_duration_text": "mid-next month pending cluster readiness",
                        "is_ambiguous": True,
                        "clarification_note": "Exact calendar date not stated.",
                        "source_references": [_make_source_ref(docx_chunk)],
                    },
                ],
                "responsibilities": [
                    {
                        "owner": "Rohan Verma",
                        "assigned_team": "Engineering Team",
                        "assigned_item": "Document Ingestion and RAG Search Module",
                        "role_or_responsibility": "Lead developer",
                        "ownership_status": "explicitly_assigned",
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                    {
                        "owner": "Priya Nair",
                        "assigned_team": "Platform Team",
                        "assigned_item": "SSO Authentication Service",
                        "role_or_responsibility": "Backend owner",
                        "ownership_status": "explicitly_assigned",
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                    {
                        "owner": "Unassigned",
                        "assigned_item": "Security Audit Checklist",
                        "role_or_responsibility": "Compliance owner",
                        "ownership_status": "unassigned",
                        "source_references": [_make_source_ref(pdf_chunk)],
                    },
                ],
                "missing_information": [
                    "Security Audit Checklist has no assigned owner.",
                    "Security Penetration Testing date is marked TBD in Q1 2027.",
                ],
                "source_documents": doc_names,
                "supporting_evidence": all_refs,
                "status": "completed",
            }

        if "Risk Detection and Delivery Forecasting Agent" in system_prompt:
            return {
                "summary": "Project delivery is Delayed/At Risk due to 14-day M2 SSO sandbox delay and unassigned QA/staging tasks.",
                "schedule_risks": [
                    {
                        "risk_title": "External vendor SSO sandbox delay",
                        "description": "Waiting on external vendor SSO sandbox access pushes M2 UAT by 14 days.",
                        "category": "Dependency",
                        "origin": "documented",
                        "likelihood": "High",
                        "impact": "High",
                        "severity": "Low",
                        "potential_consequences": "Compresses QA testing window before holiday release freeze.",
                        "recommended_mitigation": "Escalate vendor IT XML delivery before 2026-12-10.",
                        "source_document": csv_chunk["file_name"],
                        "source_references": [_make_source_ref(csv_chunk), _make_source_ref(docx_chunk)],
                    },
                    {
                        "risk_title": "CI pipeline out-of-memory failures",
                        "description": "Full integration test runs fail due to CI runner OOM limits.",
                        "category": "Technical",
                        "origin": "documented",
                        "likelihood": "Medium",
                        "impact": "Medium",
                        "severity": "Medium",
                        "potential_consequences": "Slows automated verification ahead of M2 freeze.",
                        "recommended_mitigation": "Increase CI runner memory limit.",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
                    },
                ],
                "dependency_gaps": [
                    {
                        "related_task_or_deliverable": "Load Testing Suite",
                        "dependency_description": "Staging Kubernetes cluster provisioning is unassigned and incomplete.",
                        "gap_type": "unassigned_dependency",
                        "origin": "documented",
                        "potential_impact": "Blocks M3 performance validation.",
                        "responsible_person": None,
                        "recommended_next_action": "Assign staging infrastructure and QA owners immediately.",
                        "source_references": [_make_source_ref(docx_chunk), _make_source_ref(csv_chunk)],
                    }
                ],
                "delivery_challenges": [
                    {
                        "challenge_title": "Compressed pre-holiday QA testing window",
                        "challenge_category": "schedule_conflict",
                        "description": "Insufficient QA window remains if M2 slips past 2026-12-18.",
                        "origin": "documented",
                        "source_references": [_make_source_ref(docx_chunk)],
                    }
                ],
                "delivery_forecast": {
                    "outlook": "At Risk",
                    "rationale": "M2 reports 14 Delay_Days in CSV tracker and multiple unresolved blockers exist.",
                    "forecast_basis_signals": ["M2 Delay_Days: 14", "Missing partner SSO metadata XML"],
                    "explicit_missed_or_slipped_deadlines": ["M2 pushed by 14 delay days"],
                    "documented_progress_signals": ["M1 completed on 2026-11-25"],
                    "missing_forecast_inputs": ["Confirmed Q1 2027 Security Penetration Testing date"],
                },
                "missing_information": ["No QA owner assigned for M3 Load Testing Suite."],
                "source_documents": doc_names,
                "status": "completed",
            }

        if "Blocker and Action Item Identification Agent" in system_prompt:
            return {
                "summary": "Three unresolved blockers, two pending executive decisions, and four action items extracted.",
                "pending_decisions": [
                    {
                        "decision_description": "Steering committee approval for Q1 cloud GPU budget",
                        "context": "Meeting notes pending decisions",
                        "pending_reason": "Pending CFO cost review",
                        "related_project_area": "Infrastructure Budget",
                        "decision_status": "pending",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
                    },
                    {
                        "decision_description": "EU vs US regional hosting decision",
                        "context": "Regional hosting selection",
                        "pending_reason": "Pending legal compliance confirmation",
                        "related_project_area": "Compliance & Hosting",
                        "decision_status": "unclear",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
                    },
                ],
                "resolved_decisions": [
                    {
                        "decision_description": "Approved PostgreSQL 16 database schema migration on 2026-11-18",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
                    }
                ],
                "unresolved_blockers": [
                    {
                        "blocker_title": "CI pipeline OOM failures during full integration runs",
                        "description": "Blocker B-01 fails integration test execution.",
                        "category": "Technical",
                        "related_task_or_milestone": "CI stability",
                        "impact": "Blocks full test pass confirmation",
                        "responsible_person": "Rohan Verma",
                        "current_status": "open",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
                    },
                    {
                        "blocker_title": "Missing partner SSO metadata XML",
                        "description": "Blocker B-02 blocks end-to-end authentication testing.",
                        "category": "External Dependency",
                        "related_task_or_milestone": "SSO Auth integration",
                        "impact": "Delays M2 UAT by two weeks",
                        "responsible_person": "Priya Nair",
                        "current_status": "escalated",
                        "source_document": txt_chunk["file_name"],
                        "source_references": [_make_source_ref(txt_chunk)],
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
                        "source_documents": [txt_chunk["file_name"], docx_chunk["file_name"]],
                        "source_references": [_make_source_ref(txt_chunk), _make_source_ref(docx_chunk)],
                    },
                    {
                        "action_description": "Draft onboarding guide for external reviewers",
                        "assigned_person": None,
                        "related_task": "Reviewer onboarding",
                        "due_date": None,
                        "priority": "Unknown",
                        "status": "Unknown",
                        "source_date": "2026-12-04",
                        "source_documents": [txt_chunk["file_name"]],
                        "source_references": [_make_source_ref(txt_chunk)],
                    },
                ],
                "missing_information": ["External reviewer test credentials have no stated owner."],
                "source_documents": doc_names,
                "status": "completed",
            }

        if "User Stories" in system_prompt:
            return {
                "title": "Generated Project User Stories",
                "summary": "User stories grounded across charter PDF and architecture DOCX.",
                "generated_user_stories": [
                    {
                        "story_id": "US-001",
                        "user_role": "Delivery Manager",
                        "role_requires_clarification": False,
                        "story_description": "As a Delivery Manager, I want automated milestone visibility, so that delivery slippage is flagged early.",
                        "business_value": "Cut onboarding turnaround delays by 40 percent",
                        "related_objective": "Automated milestone visibility",
                        "related_deliverable": "Document Ingestion and RAG Search Module",
                        "acceptance_criteria": [
                            "Given indexed project documents, When queried, Then milestone statuses and delays are shown."
                        ],
                        "acceptance_criteria_status": "suggested",
                        "priority": "High",
                        "source_document": pdf_chunk["file_name"],
                        "source_references": [_make_source_ref(pdf_chunk), _make_source_ref(csv_chunk)],
                        "generation_status": "suggested",
                    }
                ],
                "missing_information": ["Compliance audit user role requires stakeholder clarification."],
                "source_documents": [pdf_chunk["file_name"], csv_chunk["file_name"]],
                "status": "completed",
            }

        if "Risk Register" in system_prompt:
            return {
                "title": "Generated Project Risk Register",
                "summary": "Consolidated project risk register across CSV tracker, DOCX dependencies, and TXT blockers.",
                "project_risk_register": [
                    {
                        "risk_id": "RISK-001",
                        "risk_title": "External vendor SSO sandbox delay",
                        "risk_description": "M2 delayed 14 days waiting on vendor sandbox credentials and metadata XML.",
                        "category": "Dependency",
                        "likelihood": "High",
                        "impact": "High",
                        "severity": "Critical",
                        "source_origin": "source_document",
                        "potential_consequence": "Compresses pre-holiday QA testing window.",
                        "recommended_mitigation": "Escalate vendor XML request ahead of 2026-12-10.",
                        "contingency_action": "Execute integration checks using local OAuth mock.",
                        "contingency_is_recommendation": True,
                        "risk_status": "Open",
                        "source_documents": [csv_chunk["file_name"], docx_chunk["file_name"]],
                        "source_references": [_make_source_ref(csv_chunk), _make_source_ref(docx_chunk)],
                    }
                ],
                "missing_information": ["Vendor sandbox SLA date unavailable."],
                "source_documents": [csv_chunk["file_name"], docx_chunk["file_name"]],
                "status": "completed",
            }

        if "Action Item List" in system_prompt:
            return {
                "title": "Generated Structured Action Item List",
                "summary": "Action items merged across meeting notes and dependency specs.",
                "action_item_list": [
                    {
                        "action_id": "ACT-001",
                        "action_description": "Follow up with vendor IT team for SSO metadata XML",
                        "related_milestone": "M2",
                        "related_deliverable": "Enterprise SSO OAuth Gateway",
                        "assigned_person": "Priya Nair",
                        "due_date": "2026-12-10",
                        "priority": "High",
                        "status": "In Progress",
                        "related_blocker": "Missing partner SSO metadata XML",
                        "source_documents": [txt_chunk["file_name"], docx_chunk["file_name"]],
                        "source_references": [_make_source_ref(txt_chunk), _make_source_ref(docx_chunk)],
                    }
                ],
                "missing_information": ["Reviewer onboarding guide owner and due date unspecified."],
                "source_documents": [txt_chunk["file_name"], docx_chunk["file_name"]],
                "status": "completed",
            }

        question_section = user_prompt.split("User Question:")[-1].strip()
        lowered_q = question_section.lower()

        if "health" in lowered_q or "at risk" in lowered_q:
            return {
                "answer": "Overall health is calculated from Scope Clarity (40%), Timeline Risk (40%), and Blocker Count (20%), currently At Risk due to M2 delay and 2 open blockers.",
                "intent": "project_health",
                "facts_from_documents": ["M1 completed on 2026-11-25; M2 delayed 14 days."],
                "agent_findings_used": ["Project Health Assessment computed deterministically from Milestone 2 outputs."],
                "recommendations": ["AI Recommendation: Resolve CI OOM and vendor XML blockers to recover health score."],
                "missing_information": ["Security Audit Checklist owner and penetration testing date TBD."],
                "source_references": [_make_source_ref(csv_chunk)],
                "insufficient_evidence": False,
                "needs_clarification": False,
            }

        if "security audit" in lowered_q or "responsible" in lowered_q:
            return {
                "answer": "Security Audit Checklist is explicitly listed as owner not assigned in sample_project_charter.pdf, and Q1 2027 compliance residency signoff is unassigned.",
                "intent": "action_items_ownership",
                "facts_from_documents": ["Supporting Deliverable 3: Security Audit Checklist (Owner not assigned)."],
                "agent_findings_used": ["Scope Extraction flagged unassigned ownership for Security Audit Checklist."],
                "recommendations": ["AI Recommendation: Assign a compliance lead before M4 starts on 2027-01-16."],
                "missing_information": ["Security Audit Checklist owner is not assigned in project documents."],
                "source_references": [_make_source_ref(pdf_chunk)],
                "insufficient_evidence": False,
                "needs_clarification": False,
            }

        if "missing" in lowered_q:
            return {
                "answer": "Documented gaps include unassigned Security Audit Checklist, unassigned Load Testing Suite staging cluster owner, TBD Q1 2027 penetration testing date, and missing due date for reviewer onboarding guide.",
                "intent": "missing_info",
                "facts_from_documents": [
                    "Security Penetration Testing target TBD in Q1 2027.",
                    "Staging Kubernetes cluster provisioning is Unassigned.",
                ],
                "agent_findings_used": ["Missing information aggregated across Scope, Risk, and Blocker agents."],
                "recommendations": [],
                "missing_information": [
                    "Security Audit Checklist owner",
                    "Load Testing QA owner",
                    "Exact staging cutover date",
                ],
                "source_references": [_make_source_ref(pdf_chunk), _make_source_ref(docx_chunk)],
                "insufficient_evidence": False,
                "needs_clarification": False,
            }

        return {
            "answer": f"Grounded response for '{question_section}': M1 is Completed (2026-11-25), while M2 SSO Auth is Delayed by 14 days waiting on vendor SSO sandbox access and XML metadata (Priya Nair, due 2026-12-10); blockers include CI OOM (Rohan Verma) and missing SSO metadata.",
            "intent": "general_project_query",
            "facts_from_documents": [
                "M2 SSO Auth and Agent Integration reports Delayed status with 14 delay days.",
                "Blocker B-01 CI OOM (Rohan Verma) and B-02 SSO metadata XML (Priya Nair) remain unresolved.",
            ],
            "agent_findings_used": ["Milestone 2 Scope, Risk, and Blocker analyses integrated."],
            "recommendations": ["AI Recommendation: Prioritize vendor SSO follow-up before 2026-12-10 and allocate CI memory."],
            "missing_information": ["Confirmed vendor sandbox activation date."],
            "source_references": [_make_source_ref(csv_chunk), _make_source_ref(txt_chunk)],
            "insufficient_evidence": False,
            "needs_clarification": False,
        }


def test_end_to_end_milestone3_pipeline_validation_and_persistence(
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

    for sample_file in sorted(Path("data/sample_documents").iterdir()):
        ingestion = pipeline.ingest_file_path(sample_file)
        assert ingestion.status == "indexed"

    llm_client = UnifiedMilestone3LLM()

    scope_result, _ = extract_project_scope(retrieval_service, llm_client, agent_store, isolated_config)
    risk_result, _ = identify_project_risks(retrieval_service, llm_client, agent_store, isolated_config)
    blocker_result, _ = analyze_blockers_and_actions(retrieval_service, llm_client, agent_store, isolated_config)
    assert scope_result.status == "completed"
    assert risk_result.status == "completed"
    assert blocker_result.status == "completed"

    stories_doc, stories_record = generate_user_stories(
        retrieval_service, llm_client, agent_store, m3_store, isolated_config
    )
    risk_doc, risk_record = generate_project_risk_register(
        retrieval_service, llm_client, agent_store, m3_store, isolated_config
    )
    action_doc, action_record = generate_action_item_list(
        retrieval_service, llm_client, agent_store, m3_store, isolated_config
    )
    assert stories_doc.generated_user_stories[0].story_id == "US-001"
    assert risk_doc.project_risk_register[0].severity == "Critical"
    assert action_doc.action_item_list[0].assigned_person == "Priya Nair"

    export_dir = isolated_config.effective_generated_docs_dir
    for record in (stories_record, risk_record, action_record):
        for fmt in ("markdown", "csv", "docx", "pdf"):
            file_bytes, file_name, _ = export_generated_document(
                record, fmt, output_dir=export_dir
            )
            assert len(file_bytes) > 0
            assert (export_dir / file_name).exists()
            if fmt == "docx":
                parsed_docx = DocxDocument(io.BytesIO(file_bytes))
                assert any(p.text.strip() for p in parsed_docx.paragraphs)
            if fmt == "pdf":
                parsed_pdf = PdfReader(io.BytesIO(file_bytes))
                assert len(parsed_pdf.pages) >= 1

    health = refresh_project_health(vector_store, agent_store, m3_store, isolated_config)
    assert health.overall_health_score is not None
    assert health.scope_clarity_score == 80.0
    assert health.timeline_risk_score == 100.0
    assert health.blocker_count == 2
    assert health.overall_health_score == 46.0
    assert health.health_category == "At Risk"

    benchmark_questions = [
        "Are we on track?",
        "What are our biggest risks?",
        "What are the main project deliverables?",
        "Which milestones are approaching?",
        "What tasks are still pending?",
        "What blockers remain unresolved?",
        "Who is responsible for Security Audit?",
        "Which dependencies could delay delivery?",
        "What decisions are waiting for approval?",
        "What actions should be prioritized?",
        "What is our current project health score?",
        "Why is the project considered at risk?",
        "What information is missing from our project documents?",
        "What are the main project objectives?",
        "What has been identified as a potential delivery delay?",
    ]
    for question in benchmark_questions:
        response, turn = answer_project_question(
            user_question=question,
            retrieval_service=retrieval_service,
            llm_client=llm_client,
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )
        assert response.insufficient_evidence is False
        assert len(response.source_references) >= 1
        assert turn.role == "assistant"
        if "Security Audit" in question:
            assert "not assigned" in response.answer.lower()
            assert response.missing_information
        if "health" in question.lower() or "at risk" in question.lower():
            assert response.intent == "project_health"
            assert any("Health" in item for item in response.agent_findings_used)

    reloaded_m3_store = Milestone3Store(isolated_config.agent_results_db_path)
    assert reloaded_m3_store.get_latest_generated_document("user_stories") is not None
    assert reloaded_m3_store.get_latest_generated_document("risk_register") is not None
    assert reloaded_m3_store.get_latest_generated_document("action_items") is not None
    reloaded_health = reloaded_m3_store.get_latest_health_assessment()
    assert reloaded_health is not None and reloaded_health.overall_health_score == 46.0
    assert len(reloaded_m3_store.get_conversation_history()) == len(benchmark_questions) * 2


def test_milestone3_http_transport_error_translation(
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
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    retrieval_service = RetrievalService(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    agent_store = AgentResultStore(isolated_config.agent_results_db_path)
    m3_store = Milestone3Store(isolated_config.agent_results_db_path)

    def _error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=503, json={"error": {"message": "Service unavailable"}})

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    client = LLMClient(
        isolated_config,
        http_client=httpx.Client(transport=httpx.MockTransport(_error_handler)),
    )

    with pytest.raises(DocumentationGenerationError):
        generate_user_stories(
            retrieval_service=retrieval_service,
            llm_client=client,
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )

    with pytest.raises(AssistantError):
        answer_project_question(
            user_question="Are we on track?",
            retrieval_service=retrieval_service,
            llm_client=client,
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )


def test_database_handles_close_cleanly_and_corrupt_history_raises_storage_error(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "integrity_check.db"
    agent_store = AgentResultStore(db_path)
    m3_store = Milestone3Store(db_path)

    agent_store.save_run(
        agent_type="scope_extraction",
        project_id="p1",
        source_document_ids=["d1"],
        source_document_names=["charter.pdf"],
        structured_output={"ok": True},
        model_identifier="test-model",
        processing_status="completed",
    )
    m3_store.append_conversation_turn(
        ConversationTurn(
            turn_id="turn_1",
            project_id="p1",
            role="user",
            content="Are we on track?",
            created_at="2026-12-06T00:00:00+00:00",
        )
    )

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO health_assessments VALUES ('bad_1', 'p1', 'sig_1', 50.0, 'At Risk', 50.0, 50.0, 1, '{corrupt_json', '2026-12-06T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO conversation_messages VALUES ('bad_t', 'p1', 99, 'assistant', 'bad', '{corrupt_json', '2026-12-06T00:00:00+00:00')"
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(AgentStorageError, match="malformed"):
        m3_store.list_health_history(project_id="p1")
    with pytest.raises(AgentStorageError, match="corrupted"):
        m3_store.get_conversation_history(project_id="p1")

    db_path.unlink()
    assert not db_path.exists()
