from dataclasses import replace
from pathlib import Path

import pytest

from src.agent_models import (
    ActionItem,
    BlockerActionResult,
    DeliverableItem,
    DeliveryForecast,
    DependencyGap,
    GoalItem,
    IdentifiedRisk,
    MilestoneItem,
    PendingDecision,
    ResponsibilityItem,
    RiskForecastResult,
    ScopeExtractionResult,
    SourceReference,
    TimelineItem,
    UnresolvedBlocker,
)
from src.agent_store import AgentResultStore
from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import HealthScoringError
from src.health_scoring.health_calculator import (
    _classify_health_category,
    calculate_project_health,
    calculate_scope_clarity,
    calculate_timeline_risk,
    count_project_blockers,
    refresh_project_health,
)
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.milestone3_store import Milestone3Store
from src.vector_store import VectorStore


def _make_ref(file_name: str = "sample_project_charter.pdf") -> SourceReference:
    return SourceReference(
        document_id="doc_sample",
        file_name=file_name,
        file_type="pdf",
        chunk_id="chunk_1",
        source_location="Page 1",
        page_number=1,
        evidence_excerpt="Synthetic project evidence excerpt.",
    )


def _make_scope_result(
    *,
    assigned_owners: int = 2,
    total_owners: int = 2,
    ambiguous_timelines: int = 0,
    missing_items: list[str] | None = None,
    delayed_milestones: int = 0,
) -> ScopeExtractionResult:
    ref = _make_ref()
    responsibilities: list[ResponsibilityItem] = []
    for index in range(total_owners):
        is_assigned = index < assigned_owners
        responsibilities.append(
            ResponsibilityItem(
                owner="Priya Nair" if is_assigned else "Unassigned",
                assigned_item=f"Deliverable {index + 1}",
                role_or_responsibility="Owner",
                ownership_status="explicitly_assigned" if is_assigned else "unassigned",
                source_references=[ref],
            )
        )
    milestones = [
        MilestoneItem(
            milestone_name=f"M{index + 1}",
            objective="Deliver milestone",
            start_date="2026-11-01",
            end_date="2026-12-18",
            completion_status="delayed" if index < delayed_milestones else "in_progress",
            source_references=[ref],
        )
        for index in range(max(1, delayed_milestones))
    ]
    timelines = [
        TimelineItem(
            event_or_deadline="M2 Deadline",
            timeline_type="milestone_deadline",
            date_or_duration_text="2026-12-18" if idx >= ambiguous_timelines else "mid-next month",
            is_ambiguous=idx < ambiguous_timelines,
            source_references=[ref],
        )
        for idx in range(max(1, ambiguous_timelines))
    ]
    return ScopeExtractionResult(
        project_overview="Atlas Portal Modernization overview.",
        project_goals=[
            GoalItem(
                title="Unified Onboarding",
                description="Reduce delays.",
                goal_type="primary_goal",
                origin="documented",
                source_references=[ref],
            )
        ],
        objectives=[
            GoalItem(
                title="Milestone Visibility",
                description="Provide visibility.",
                goal_type="secondary_objective",
                origin="documented",
                source_references=[ref],
            )
        ],
        deliverables=[
            DeliverableItem(
                name="RAG Engine",
                category="software_module",
                description="Semantic retrieval.",
                source_document="sample_project_charter.pdf",
                source_references=[ref],
            )
        ],
        milestones=milestones,
        timelines=timelines,
        responsibilities=responsibilities,
        missing_information=missing_items or [],
        source_documents=["sample_project_charter.pdf"],
        status="completed",
    )


def _make_risk_result(
    *,
    outlook: str = "On Track",
    severities: list[str] | None = None,
    gap_count: int = 0,
    slipped_count: int = 0,
) -> RiskForecastResult:
    ref = _make_ref("sample_risk_and_milestone_tracker.csv")
    risks = [
        IdentifiedRisk(
            risk_title=f"Risk {idx + 1}",
            description="Documented risk description.",
            category="Schedule",
            origin="documented",
            likelihood="High" if sev == "High" else "Low",
            impact="High" if sev in {"High", "Medium"} else "Low",
            severity=sev,
            potential_consequences="Schedule slippage.",
            recommended_mitigation="Escalate dependency.",
            source_document="sample_risk_and_milestone_tracker.csv",
            source_references=[ref],
        )
        for idx, sev in enumerate(severities or [])
    ]
    gaps = [
        DependencyGap(
            related_task_or_deliverable=f"Gap {idx + 1}",
            dependency_description="Missing upstream signoff.",
            gap_type="external_dependency",
            origin="documented",
            potential_impact="Blocks downstream verification.",
            recommended_next_action="Request signoff.",
            source_references=[ref],
        )
        for idx in range(gap_count)
    ]
    return RiskForecastResult(
        summary="Deterministic risk forecast fixture.",
        schedule_risks=risks,
        dependency_gaps=gaps,
        delivery_challenges=[],
        delivery_forecast=DeliveryForecast(
            outlook=outlook,
            rationale="Forecast rationale grounded in tracker.",
            explicit_missed_or_slipped_deadlines=[f"Slip {i + 1}" for i in range(slipped_count)],
        ),
        missing_information=[],
        source_documents=["sample_risk_and_milestone_tracker.csv"],
        status="completed",
    )


def _make_blocker_result(
    *,
    duplicate_blockers: bool = False,
    open_blockers: int = 1,
    blocked_tasks: int = 0,
    pending_decisions: int = 1,
) -> BlockerActionResult:
    ref = _make_ref("sample_meeting_notes.txt")
    blockers: list[UnresolvedBlocker] = []
    if duplicate_blockers:
        blockers.extend(
            [
                UnresolvedBlocker(
                    blocker_title="Missing partner SSO metadata XML",
                    description="Vendor IT XML missing.",
                    category="External Dependency",
                    related_task_or_milestone="SSO Auth integration",
                    impact="Blocks testing.",
                    responsible_person="Priya Nair",
                    current_status="escalated",
                    source_document="sample_meeting_notes.txt",
                    source_references=[ref],
                ),
                UnresolvedBlocker(
                    blocker_title="Missing partner SSO metadata XML file",
                    description="Duplicate mention in sync notes.",
                    category="External Dependency",
                    related_task_or_milestone="SSO Auth integration",
                    impact="Blocks UAT.",
                    responsible_person="Priya Nair",
                    current_status="open",
                    source_document="sample_meeting_notes.txt",
                    source_references=[ref],
                ),
            ]
        )
    else:
        distinct_blockers = [
            ("Out-of-memory failure in CI pipeline", "Automated integration suite"),
            ("Expired staging wildcard TLS certificate", "Enterprise SSO gateway"),
            ("Missing database read-replica credentials", "Analytics reporting export"),
        ]
        for idx in range(open_blockers):
            title, task_name = distinct_blockers[idx % len(distinct_blockers)]
            if idx >= len(distinct_blockers):
                title = f"{title} tier-{idx}"
            blockers.append(
                UnresolvedBlocker(
                    blocker_title=title,
                    description="Critical blocker.",
                    category="Technical",
                    related_task_or_milestone=task_name,
                    impact="Stops progress.",
                    responsible_person="Rohan Verma",
                    current_status="open",
                    source_document="sample_meeting_notes.txt",
                    source_references=[ref],
                )
            )

    actions = [
        ActionItem(
            action_description=f"Resolve blocked task {idx + 1}",
            assigned_person="Ananya Das",
            related_task=f"Staging cluster {idx + 1}",
            priority="High",
            status="Blocked",
            source_documents=["sample_meeting_notes.txt"],
            source_references=[ref],
        )
        for idx in range(blocked_tasks)
    ]
    decisions = [
        PendingDecision(
            decision_description=f"Pending approval {idx + 1}",
            context="Budget discussion",
            pending_reason="Awaiting signoff",
            related_project_area="Cloud Infrastructure",
            decision_status="pending",
            source_document="sample_meeting_notes.txt",
            source_references=[ref],
        )
        for idx in range(pending_decisions)
    ]
    return BlockerActionResult(
        summary="Deterministic blocker fixture.",
        pending_decisions=decisions,
        resolved_decisions=[],
        unresolved_blockers=blockers,
        assigned_action_items=actions,
        duplicate_actions_merged_count=0,
        missing_information=[],
        source_documents=["sample_meeting_notes.txt"],
        status="completed",
    )


def test_scope_clarity_calculation_complete_and_penalized() -> None:
    perfect_scope = _make_scope_result(assigned_owners=2, total_owners=2, ambiguous_timelines=0)
    perfect_dim = calculate_scope_clarity(perfect_scope)
    assert perfect_dim.status == "calculated"
    assert perfect_dim.score == 100.0

    gapped_scope = _make_scope_result(
        assigned_owners=1,
        total_owners=2,
        ambiguous_timelines=1,
        missing_items=["Owner not assigned for Audit Checklist", "Q1 audit date TBD"],
    )
    gapped_dim = calculate_scope_clarity(gapped_scope)
    assert gapped_dim.score == 72.5


def test_timeline_risk_calculation_is_deterministic_and_inverted_for_health() -> None:
    low_risk = _make_risk_result(outlook="On Track", severities=[], gap_count=0, slipped_count=0)
    low_dim = calculate_timeline_risk(low_risk, scope_result=_make_scope_result())
    assert low_dim.status == "calculated"
    assert low_dim.score == 10.0
    assert low_dim.normalized_health_contribution == 90.0

    high_risk = _make_risk_result(
        outlook="Delayed",
        severities=["High", "Critical"],
        gap_count=2,
        slipped_count=1,
    )
    high_dim = calculate_timeline_risk(
        high_risk,
        scope_result=_make_scope_result(delayed_milestones=1),
    )
    assert high_dim.score == 100.0
    assert high_dim.normalized_health_contribution == 0.0


def test_blocker_counting_deduplicates_and_excludes_pending_decisions() -> None:
    blocker_data = _make_blocker_result(
        duplicate_blockers=True,
        blocked_tasks=1,
        pending_decisions=2,
    )
    dim, open_count, _, blocked_task_count, pending_count = count_project_blockers(
        blocker_data, penalty_per_blocker=15.0
    )
    assert open_count == 1
    assert blocked_task_count == 1
    assert pending_count == 2
    assert dim.raw_count == 2
    assert dim.score == 70.0


def test_overall_health_weights_categories_and_partial_data(isolated_config: AppConfig) -> None:
    assessment = calculate_project_health(
        scope_result=_make_scope_result(),
        risk_result=_make_risk_result(outlook="On Track"),
        blocker_result=_make_blocker_result(open_blockers=1, blocked_tasks=0),
        config=isolated_config,
    )
    assert assessment.overall_health_score == 93.0
    assert assessment.health_category == "Healthy"
    assert assessment.is_partial_assessment is False

    partial = calculate_project_health(
        scope_result=_make_scope_result(),
        risk_result=None,
        blocker_result=_make_blocker_result(open_blockers=2, blocked_tasks=0),
        config=isolated_config,
    )
    assert partial.is_partial_assessment is True
    assert partial.timeline_risk_score is None
    assert partial.overall_health_score == 90.0

    insufficient = calculate_project_health(
        scope_result=None,
        risk_result=None,
        blocker_result=None,
        config=isolated_config,
    )
    assert insufficient.overall_health_score is None
    assert insufficient.health_category == "Insufficient Data"


def test_health_score_updates_with_signature_and_persists_history(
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
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    agent_store = AgentResultStore(isolated_config.agent_results_db_path)
    m3_store = Milestone3Store(isolated_config.agent_results_db_path)

    initial_assessment = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert initial_assessment.health_category == "Insufficient Data"

    agent_store.save_run(
        agent_type="scope_extraction",
        project_id="default_project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_scope_result().model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )
    agent_store.save_run(
        agent_type="risk_forecasting",
        project_id="default_project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_risk_result(outlook="On Track").model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )
    agent_store.save_run(
        agent_type="blocker_action",
        project_id="default_project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_blocker_result(open_blockers=1).model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )

    healthy_run = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert healthy_run.overall_health_score == 93.0
    assert healthy_run.health_category == "Healthy"

    cached_run = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert cached_run.assessment_id == healthy_run.assessment_id

    agent_store.save_run(
        agent_type="risk_forecasting",
        project_id="default_project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_risk_result(
            outlook="Delayed", severities=["High", "Critical"], gap_count=2
        ).model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )
    agent_store.save_run(
        agent_type="blocker_action",
        project_id="default_project",
        source_document_ids=["doc_1"],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_blocker_result(open_blockers=3, blocked_tasks=2).model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )

    degraded_run = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert degraded_run.overall_health_score == 45.0
    assert degraded_run.health_category == "At Risk"

    history = Milestone3Store(isolated_config.agent_results_db_path).list_health_history()
    assert len(history) == 3

    invalid_config = replace(isolated_config, health_blocker_penalty_per_item=0.0)
    with pytest.raises(HealthScoringError):
        calculate_project_health(
            scope_result=None,
            risk_result=None,
            blocker_result=None,
            config=invalid_config,
        )


def test_health_category_boundaries_and_empty_corpus_after_deletion(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
) -> None:
    assert _classify_health_category(100.0, isolated_config) == "Healthy"
    assert _classify_health_category(80.0, isolated_config) == "Healthy"
    assert _classify_health_category(79.9, isolated_config) == "Needs Attention"
    assert _classify_health_category(60.0, isolated_config) == "Needs Attention"
    assert _classify_health_category(59.9, isolated_config) == "At Risk"
    assert _classify_health_category(40.0, isolated_config) == "At Risk"
    assert _classify_health_category(39.9, isolated_config) == "Critical"
    assert _classify_health_category(0.0, isolated_config) == "Critical"

    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    ingestion = pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    agent_store = AgentResultStore(isolated_config.agent_results_db_path)
    m3_store = Milestone3Store(isolated_config.agent_results_db_path)
    agent_store.save_run(
        agent_type="scope_extraction",
        project_id="default_project",
        source_document_ids=[ingestion.document_id],
        source_document_names=["sample_project_charter.pdf"],
        structured_output=_make_scope_result().model_dump(),
        model_identifier="test-model",
        processing_status="completed",
    )

    populated_health = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert populated_health.overall_health_score == 100.0
    assert populated_health.health_category == "Healthy"

    pipeline.delete_document(ingestion.document_id)
    post_delete_health = refresh_project_health(
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=m3_store,
        config=isolated_config,
    )
    assert post_delete_health.overall_health_score is None
    assert post_delete_health.health_category == "Insufficient Data"
