import csv
import io
from pathlib import Path
from typing import Any

import pytest
from docx import Document as DocxDocument
from pypdf import PdfReader

from src.agent_store import AgentResultStore
from src.config import AppConfig
from src.documentation_generation.doc_exporter import export_generated_document
from src.documentation_generation.doc_generator import (
    generate_action_item_list,
    generate_project_risk_register,
    generate_user_stories,
)
from src.embedding_service import EmbeddingService
from src.exceptions import (
    AgentValidationError,
    DocumentExportError,
    DocumentationGenerationError,
    RetrievalError,
)
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.milestone3_models import GeneratedDocumentRecord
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


def _build_services(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> tuple[
    DocumentIngestionPipeline,
    RetrievalService,
    AgentResultStore,
    Milestone3Store,
]:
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
    milestone3_store = Milestone3Store(isolated_config.agent_results_db_path)
    return pipeline, retrieval_service, agent_store, milestone3_store


class DocumentationStubLLM:
    def __init__(self, mode: str = "valid") -> None:
        self.mode = mode

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        chunks = _parse_prompt_chunks(user_prompt)
        primary = chunks[0]
        ref = {
            "document_id": primary["document_id"],
            "file_name": primary["file_name"],
            "file_type": primary["file_type"],
            "chunk_id": primary["chunk_id"],
            "source_location": primary["source_location"],
            "page_number": primary["page_number"],
            "evidence_excerpt": primary["text"][:120],
        }

        if "User Stories" in system_prompt:
            if self.mode == "bad_story_format":
                return {
                    "title": "Generated Project User Stories",
                    "summary": "Invalid format check.",
                    "generated_user_stories": [
                        {
                            "story_id": "US-001",
                            "user_role": "Delivery Manager",
                            "role_requires_clarification": False,
                            "story_description": "Build automated milestone visibility without standard format.",
                            "business_value": "Early delay visibility",
                            "related_objective": "Milestone tracking",
                            "related_deliverable": "Milestone Tracker",
                            "acceptance_criteria": ["Display overdue milestones"],
                            "acceptance_criteria_status": "suggested",
                            "priority": "High",
                            "source_document": primary["file_name"],
                            "source_references": [ref],
                            "generation_status": "suggested",
                        }
                    ],
                    "missing_information": [],
                    "source_documents": [primary["file_name"]],
                    "status": "completed",
                }
            if self.mode == "fabricated_chunk":
                bad_ref = dict(ref)
                bad_ref["chunk_id"] = "fabricated_chunk_999"
                return {
                    "title": "Generated Project User Stories",
                    "summary": "Fabricated citation check.",
                    "generated_user_stories": [
                        {
                            "story_id": "US-001",
                            "user_role": "Delivery Manager",
                            "role_requires_clarification": False,
                            "story_description": "As a Delivery Manager, I want milestone visibility, so that schedule risks are identified early.",
                            "business_value": "Early visibility",
                            "related_objective": "Automated milestone visibility",
                            "related_deliverable": "RAG Search Module",
                            "acceptance_criteria": ["Given indexed files, When queried, Then milestones appear."],
                            "acceptance_criteria_status": "suggested",
                            "priority": "High",
                            "source_document": primary["file_name"],
                            "source_references": [bad_ref],
                            "generation_status": "extracted",
                        }
                    ],
                    "missing_information": [],
                    "source_documents": [primary["file_name"]],
                    "status": "completed",
                }
            return {
                "title": "Generated Project User Stories",
                "summary": "Grounded user stories derived from charter and architecture specs.",
                "generated_user_stories": [
                    {
                        "story_id": "US-001",
                        "user_role": "Delivery Manager",
                        "role_requires_clarification": False,
                        "story_description": "As a Delivery Manager, I want automated milestone visibility, so that delivery delays are flagged before release freezes.",
                        "business_value": "Cut onboarding turnaround time by 40 percent",
                        "related_objective": "Provide automated milestone visibility for delivery managers",
                        "related_deliverable": "Document Ingestion and RAG Search Module",
                        "acceptance_criteria": [
                            "Given uploaded charter and schedule docs, When processed, Then milestones and statuses are searchable."
                        ],
                        "acceptance_criteria_status": "suggested",
                        "priority": "High",
                        "source_document": primary["file_name"],
                        "source_references": [ref],
                        "generation_status": "suggested",
                    },
                    {
                        "story_id": "US-002",
                        "user_role": "Unspecified Role (clarification required)",
                        "role_requires_clarification": True,
                        "story_description": "As an Unspecified Role, I want enterprise SSO login via OAuth gateway, so that onboarding access is authenticated.",
                        "business_value": "Centralized authenticated access",
                        "related_objective": "Unified customer onboarding portal",
                        "related_deliverable": "SSO Authentication Service",
                        "acceptance_criteria": [
                            "Given vendor SSO metadata XML, When logging in, Then enterprise authentication succeeds."
                        ],
                        "acceptance_criteria_status": "suggested",
                        "priority": "High",
                        "source_document": primary["file_name"],
                        "source_references": [ref],
                        "generation_status": "suggested",
                    },
                ],
                "missing_information": [
                    "Specific end-user persona for SSO Onboarding Portal sign-in requires stakeholder clarification."
                ],
                "source_documents": [primary["file_name"]],
                "status": "completed",
            }

        if "Risk Register" in system_prompt:
            return {
                "title": "Generated Project Risk Register",
                "summary": "Structured risk register consolidating duplicate vendor SSO sandbox risks.",
                "project_risk_register": [
                    {
                        "risk_id": "RSK-001",
                        "risk_title": "External vendor SSO sandbox delay",
                        "risk_description": "Vendor sandbox access delay pushes M2 UAT by 14 days.",
                        "category": "Dependency",
                        "likelihood": "High",
                        "impact": "High",
                        "severity": "Low",
                        "source_origin": "source_document",
                        "potential_consequence": "Delays SSO authentication testing and compresses QA window.",
                        "recommended_mitigation": "Escalate sandbox provisioning with vendor IT before 2026-12-10.",
                        "contingency_action": "Run mock OAuth integration tests while awaiting vendor metadata.",
                        "contingency_is_recommendation": True,
                        "risk_status": "Open",
                        "source_documents": [primary["file_name"]],
                        "source_references": [ref],
                    },
                    {
                        "risk_id": "RSK-002",
                        "risk_title": "External vendor SSO sandbox delayed",
                        "risk_description": "Vendor sandbox credentials not provisioned for M2 SSO Auth.",
                        "category": "Dependency",
                        "likelihood": "High",
                        "impact": "High",
                        "severity": "Low",
                        "source_origin": "risk_detection_agent",
                        "potential_consequence": "Compresses UAT schedule before holiday freeze.",
                        "recommended_mitigation": "Track daily vendor ticket escalation.",
                        "contingency_action": "Decouple core portal RAG QA from SSO gate.",
                        "contingency_is_recommendation": True,
                        "risk_status": "Open",
                        "source_documents": [primary["file_name"]],
                        "source_references": [ref],
                    },
                    {
                        "risk_id": "RSK-003",
                        "risk_title": "Unassigned QA owner for Load Testing Suite",
                        "risk_description": "Staging Kubernetes cluster provisioning and Load Testing Suite lack an assigned QA owner.",
                        "category": "Resource",
                        "likelihood": "Medium",
                        "impact": "High",
                        "severity": "Low",
                        "source_origin": "newly_inferred",
                        "potential_consequence": "M3 load testing readiness cannot verify production scaling.",
                        "recommended_mitigation": "Assign QA lead ownership before M2 signoff.",
                        "contingency_action": "Scope automated synthetic load runs in staging.",
                        "contingency_is_recommendation": True,
                        "risk_status": "Open",
                        "source_documents": [primary["file_name"]],
                        "source_references": [ref],
                    },
                ],
                "missing_information": ["Vendor sandbox SLA date remains unconfirmed."],
                "source_documents": [primary["file_name"]],
                "status": "completed",
            }

        return {
            "title": "Generated Structured Action Item List",
            "summary": "Action items compiled from weekly project sync and tracker.",
            "action_item_list": [
                {
                    "action_id": "ACT-001",
                    "action_description": "Follow up with vendor IT team for SSO metadata XML",
                    "related_milestone": "M2",
                    "related_deliverable": "SSO Auth integration",
                    "assigned_person": "Priya Nair",
                    "due_date": "2026-12-10",
                    "priority": "High",
                    "status": "In Progress",
                    "related_blocker": "Missing partner SSO metadata XML",
                    "source_documents": [primary["file_name"]],
                    "source_references": [ref],
                },
                {
                    "action_id": "ACT-002",
                    "action_description": "Follow up with vendor IT team for SSO metadata XML",
                    "related_milestone": "M2",
                    "related_deliverable": "SSO Authentication Service",
                    "assigned_person": "Priya Nair",
                    "due_date": "2026-12-10",
                    "priority": "High",
                    "status": "In Progress",
                    "related_blocker": "Missing partner SSO metadata XML",
                    "source_documents": [primary["file_name"]],
                    "source_references": [ref],
                },
                {
                    "action_id": "ACT-003",
                    "action_description": "Draft onboarding guide for external reviewers",
                    "related_milestone": None,
                    "related_deliverable": "External reviewer onboarding",
                    "assigned_person": None,
                    "due_date": None,
                    "priority": "Unknown",
                    "status": "Unknown",
                    "related_blocker": "External reviewer test credentials pending",
                    "source_documents": [primary["file_name"]],
                    "source_references": [ref],
                },
            ],
            "missing_information": ["Owner and due date missing for external reviewer onboarding guide."],
            "source_documents": [primary["file_name"]],
            "status": "completed",
        }


def test_generate_user_stories_validates_format_missing_roles_and_exports(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    pipeline, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))
    pipeline.ingest_file_path(Path("data/sample_documents/sample_architecture_and_dependencies.docx"))

    story_doc, record = generate_user_stories(
        retrieval_service=retrieval_service,
        llm_client=DocumentationStubLLM(),
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )

    assert story_doc.status == "completed"
    assert len(story_doc.generated_user_stories) == 2
    assert story_doc.generated_user_stories[0].role_requires_clarification is False
    assert story_doc.generated_user_stories[1].role_requires_clarification is True
    assert story_doc.generated_user_stories[1].acceptance_criteria_status == "suggested"
    assert record.doc_type == "user_stories"
    assert m3_store.get_latest_generated_document("user_stories") is not None

    export_dir = isolated_config.effective_generated_docs_dir
    md_bytes, md_name, md_mime = export_generated_document(record, "markdown", output_dir=export_dir)
    csv_bytes, csv_name, csv_mime = export_generated_document(record, "csv", output_dir=export_dir)
    docx_bytes, docx_name, docx_mime = export_generated_document(record, "docx", output_dir=export_dir)
    pdf_bytes, pdf_name, pdf_mime = export_generated_document(record, "pdf", output_dir=export_dir)

    assert md_name.endswith(".md") and md_mime == "text/markdown"
    assert "US-001" in md_bytes.decode("utf-8")

    csv_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert csv_name.endswith(".csv") and csv_mime == "text/csv"
    assert len(csv_rows) == 3

    parsed_docx = DocxDocument(io.BytesIO(docx_bytes))
    docx_text = "\n".join(paragraph.text for paragraph in parsed_docx.paragraphs)
    assert docx_name.endswith(".docx")
    assert "US-001" in docx_text and "US-002" in docx_text

    parsed_pdf = PdfReader(io.BytesIO(pdf_bytes))
    pdf_text = "\n".join(page.extract_text() or "" for page in parsed_pdf.pages)
    assert pdf_name.endswith(".pdf") and pdf_mime == "application/pdf"
    assert "US-001" in pdf_text and "Delivery Manager" in pdf_text

    assert (export_dir / pdf_name).exists()
    assert not any(
        path.name == pdf_name for path in isolated_config.uploads_dir.iterdir()
    )


def test_user_story_rejects_invalid_story_format_and_fabricated_chunk_id(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    pipeline, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    with pytest.raises(AgentValidationError, match="schema validation"):
        generate_user_stories(
            retrieval_service=retrieval_service,
            llm_client=DocumentationStubLLM(mode="bad_story_format"),
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )

    with pytest.raises(AgentValidationError, match="unknown chunk_id"):
        generate_user_stories(
            retrieval_service=retrieval_service,
            llm_client=DocumentationStubLLM(mode="fabricated_chunk"),
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )

    latest_failed = m3_store.get_latest_generated_document("user_stories")
    assert latest_failed is not None
    assert latest_failed.status == "failed"


def test_generate_risk_register_enforces_severity_and_deduplicates_risks(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    pipeline, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_risk_and_milestone_tracker.csv"))

    risk_doc, record = generate_project_risk_register(
        retrieval_service=retrieval_service,
        llm_client=DocumentationStubLLM(),
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )

    assert risk_doc.status == "completed"
    assert risk_doc.duplicate_risks_merged_count == 1
    assert len(risk_doc.project_risk_register) == 2
    assert risk_doc.project_risk_register[0].severity == "Critical"
    assert risk_doc.project_risk_register[1].severity == "High"
    assert risk_doc.project_risk_register[0].contingency_is_recommendation is True

    csv_bytes, _, _ = export_generated_document(record, "csv")
    pdf_bytes, _, _ = export_generated_document(record, "pdf")
    assert "RISK-001" in csv_bytes.decode("utf-8")
    assert "RISK-002" in "\n".join(
        page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages
    )


def test_generate_action_item_list_deduplicates_and_marks_unassigned(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    pipeline, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_meeting_notes.txt"))

    action_doc, record = generate_action_item_list(
        retrieval_service=retrieval_service,
        llm_client=DocumentationStubLLM(),
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )

    assert action_doc.status == "completed"
    assert action_doc.duplicate_actions_merged_count == 1
    assert len(action_doc.action_item_list) == 2
    unassigned = action_doc.action_item_list[1]
    assert unassigned.assigned_person is None
    assert unassigned.due_date is None
    assert unassigned.status == "Unassigned"

    docx_bytes, _, _ = export_generated_document(record, "docx")
    docx_text = "\n".join(p.text for p in DocxDocument(io.BytesIO(docx_bytes)).paragraphs)
    assert "Priya Nair" in docx_text and "Unassigned" in docx_text


def test_documentation_generation_handles_empty_store_and_export_errors(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    _, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )

    with pytest.raises(RetrievalError, match="No indexed documents"):
        generate_user_stories(
            retrieval_service=retrieval_service,
            llm_client=DocumentationStubLLM(),
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )

    failed_record = m3_store.save_generated_document(
        doc_type="risk_register",
        project_id="default_project",
        source_document_ids=[],
        source_document_names=[],
        structured_output={},
        model_identifier="test-model",
        status="failed",
        error_message="Simulated generation failure",
    )
    with pytest.raises(DocumentExportError, match="failed or empty"):
        export_generated_document(failed_record, "markdown")

    with pytest.raises(DocumentExportError):
        export_generated_document(failed_record, "xml")


def test_pdf_export_preserves_unicode_punctuation_and_sanitizes_project_id(
    tmp_path: Path,
) -> None:
    record = GeneratedDocumentRecord(
        generation_id="gen_unicode",
        doc_type="user_stories",
        project_id="../../unsafe/project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output={
            "title": "Generated Project User Stories",
            "summary": "Review — Charter & Architecture’s deliverables – Phase 1→2.",
            "generated_user_stories": [
                {
                    "story_id": "US-001",
                    "user_role": "Delivery Manager",
                    "role_requires_clarification": False,
                    "story_description": "As a Delivery Manager, I want milestone tracking — live alerts, so that delays are prevented.",
                    "business_value": "Early detection",
                    "related_objective": "Milestone tracking",
                    "related_deliverable": "Dashboard",
                    "acceptance_criteria": ["Given delayed dates — When updated — Then show warning."],
                    "acceptance_criteria_status": "suggested",
                    "priority": "High",
                    "source_document": "sample_project_charter.pdf",
                    "source_references": [
                        {
                            "document_id": "doc_1",
                            "file_name": "sample_project_charter.pdf",
                            "file_type": "PDF",
                            "chunk_id": "chunk_1",
                            "source_location": "Page 1",
                            "page_number": 1,
                            "evidence_excerpt": "Milestone tracking",
                        }
                    ],
                    "generation_status": "suggested",
                }
            ],
            "missing_information": [],
            "source_documents": ["sample_project_charter.pdf"],
            "status": "completed",
        },
        generated_at="2026-12-06T00:00:00+00:00",
        model_identifier="test-model",
        status="completed",
    )

    export_dir = tmp_path / "generated_documents"
    pdf_bytes, file_name, _ = export_generated_document(
        record, "pdf", output_dir=export_dir
    )
    assert "/" not in file_name and ".." not in file_name
    assert (export_dir / file_name).exists()

    extracted_pdf = "\n".join(
        page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages
    )
    assert "?" not in extracted_pdf
    assert "Phase 1->2" in extracted_pdf


def test_user_story_rejects_out_of_order_clauses(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    pipeline, retrieval_service, agent_store, m3_store = _build_services(
        isolated_config, shared_embedding_service
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    class OutOfOrderStoryLLM:
        def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
            chunks = _parse_prompt_chunks(user_prompt)
            primary = chunks[0]
            ref = {
                "document_id": primary["document_id"],
                "file_name": primary["file_name"],
                "file_type": primary["file_type"],
                "chunk_id": primary["chunk_id"],
                "source_location": primary["source_location"],
                "page_number": primary["page_number"],
                "evidence_excerpt": primary["text"][:100],
            }
            return {
                "title": "Generated Project User Stories",
                "summary": "Clause ordering check.",
                "generated_user_stories": [
                    {
                        "story_id": "US-001",
                        "user_role": "Delivery Manager",
                        "role_requires_clarification": False,
                        "story_description": "So that delays stop, I want milestone tracking as a Delivery Manager.",
                        "business_value": "Early alerts",
                        "related_objective": "Visibility",
                        "related_deliverable": "Dashboard",
                        "acceptance_criteria": ["Visible alerts"],
                        "acceptance_criteria_status": "suggested",
                        "priority": "High",
                        "source_document": primary["file_name"],
                        "source_references": [ref],
                        "generation_status": "suggested",
                    }
                ],
                "missing_information": [],
                "source_documents": [primary["file_name"]],
                "status": "completed",
            }

    with pytest.raises(AgentValidationError, match="schema validation"):
        generate_user_stories(
            retrieval_service=retrieval_service,
            llm_client=OutOfOrderStoryLLM(),
            agent_store=agent_store,
            milestone3_store=m3_store,
            config=isolated_config,
        )
