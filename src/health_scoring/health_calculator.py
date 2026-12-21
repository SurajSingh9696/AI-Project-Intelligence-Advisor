import hashlib
import json
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher

from src.agent_models import (
    BlockerActionResult,
    RiskForecastResult,
    ScopeExtractionResult,
    UnresolvedBlocker,
)
from src.agent_store import AgentResultStore
from src.config import AppConfig
from src.exceptions import HealthScoringError
from src.milestone3_models import DimensionScore, HealthAssessment, HealthCategory
from src.milestone3_store import Milestone3Store
from src.models import IndexedDocumentSummary
from src.vector_store import VectorStore

NORMALIZE_PATTERN = re.compile(r"[^a-z0-9\s]+")

RISK_SEVERITY_PENALTY = {
    "Low": 3.0,
    "Medium": 7.0,
    "High": 12.0,
    "Critical": 18.0,
}


def _normalize_label(text: str) -> str:
    return " ".join(NORMALIZE_PATTERN.sub(" ", text.lower()).split())


def _deduplicate_blockers(
    blockers: list[UnresolvedBlocker],
) -> list[UnresolvedBlocker]:
    unique_blockers: list[UnresolvedBlocker] = []
    for candidate in blockers:
        candidate_key = _normalize_label(
            f"{candidate.blocker_title} {candidate.related_task_or_milestone}"
        )
        is_duplicate = False
        for existing in unique_blockers:
            existing_key = _normalize_label(
                f"{existing.blocker_title} {existing.related_task_or_milestone}"
            )
            if SequenceMatcher(None, candidate_key, existing_key).ratio() >= 0.82:
                is_duplicate = True
                break
        if not is_duplicate:
            unique_blockers.append(candidate)
    return unique_blockers


def calculate_scope_clarity(
    scope_result: ScopeExtractionResult | None,
    weight: float = 0.40,
) -> DimensionScore:
    if scope_result is None or scope_result.status == "insufficient_information":
        return DimensionScore(
            dimension_name="scope_clarity",
            score=None,
            normalized_health_contribution=None,
            weight=weight,
            status="insufficient_data",
            explanation="Insufficient scope data available. Run Scope Extraction on project documents first.",
            factors=[],
            source_documents=scope_result.source_documents if scope_result else [],
        )

    score = 0.0
    factors: list[str] = []

    if scope_result.project_goals:
        score += 25.0
        factors.append(f"+25.0: {len(scope_result.project_goals)} project goal(s) defined")
    else:
        factors.append("+0.0: No primary project goals identified")

    if scope_result.objectives:
        score += 10.0
        factors.append(f"+10.0: {len(scope_result.objectives)} secondary objective(s) defined")
    else:
        factors.append("+0.0: No secondary objectives identified")

    if scope_result.deliverables:
        score += 20.0
        factors.append(f"+20.0: {len(scope_result.deliverables)} deliverable(s) identified")
    else:
        factors.append("+0.0: No deliverables identified")

    if scope_result.milestones:
        dated_milestones = sum(
            1
            for milestone in scope_result.milestones
            if milestone.start_date is not None or milestone.end_date is not None
        )
        milestone_points = 20.0 if dated_milestones > 0 else 10.0
        score += milestone_points
        factors.append(
            f"+{milestone_points:.1f}: {len(scope_result.milestones)} milestone(s) specified ({dated_milestones} with dates)"
        )
    else:
        factors.append("+0.0: No milestones specified")

    if scope_result.responsibilities:
        assigned_count = sum(
            1
            for resp in scope_result.responsibilities
            if resp.ownership_status == "explicitly_assigned"
        )
        ratio = assigned_count / len(scope_result.responsibilities)
        resp_points = round(15.0 * ratio, 1)
        score += resp_points
        factors.append(
            f"+{resp_points:.1f}: {assigned_count}/{len(scope_result.responsibilities)} responsibilities explicitly assigned"
        )
    else:
        factors.append("+0.0: No responsibilities documented")

    if scope_result.timelines:
        clear_count = sum(1 for item in scope_result.timelines if not item.is_ambiguous)
        timeline_ratio = clear_count / len(scope_result.timelines)
        timeline_points = round(10.0 * timeline_ratio, 1)
        score += timeline_points
        factors.append(
            f"+{timeline_points:.1f}: {clear_count}/{len(scope_result.timelines)} timeline items unambiguous"
        )
    else:
        factors.append("+0.0: No timeline items extracted")

    missing_count = len(scope_result.missing_information)
    if missing_count > 0:
        penalty = min(25.0, missing_count * 5.0)
        score -= penalty
        factors.append(f"-{penalty:.1f}: {missing_count} missing scope information item(s)")

    clamped_score = round(max(0.0, min(100.0, score)), 1)
    return DimensionScore(
        dimension_name="scope_clarity",
        score=clamped_score,
        normalized_health_contribution=clamped_score,
        weight=weight,
        status="calculated",
        explanation=f"Scope clarity scored {clamped_score:.1f}/100 based on goals, deliverables, dated milestones, ownership coverage, timeline clarity, and missing gaps.",
        factors=factors,
        source_documents=scope_result.source_documents,
    )


def calculate_timeline_risk(
    risk_result: RiskForecastResult | None,
    scope_result: ScopeExtractionResult | None = None,
    weight: float = 0.40,
) -> DimensionScore:
    if risk_result is None or (
        risk_result.status == "insufficient_information"
        and risk_result.delivery_forecast.outlook == "Insufficient Information"
    ):
        return DimensionScore(
            dimension_name="timeline_risk",
            score=None,
            normalized_health_contribution=None,
            weight=weight,
            status="insufficient_data",
            explanation="Insufficient schedule or risk data available. Run Risk Detection & Forecasting first.",
            factors=[],
            source_documents=risk_result.source_documents if risk_result else [],
        )

    outlook = risk_result.delivery_forecast.outlook
    if outlook == "Insufficient Information":
        return DimensionScore(
            dimension_name="timeline_risk",
            score=None,
            normalized_health_contribution=None,
            weight=weight,
            status="insufficient_data",
            explanation="Delivery forecast reported Insufficient Information; timeline risk cannot be reliably scored.",
            factors=risk_result.delivery_forecast.missing_forecast_inputs,
            source_documents=risk_result.source_documents,
        )

    outlook_base = {
        "On Track": 10.0,
        "At Risk": 40.0,
        "Delayed": 65.0,
    }.get(outlook, 40.0)

    risk_points = outlook_base
    factors: list[str] = [f"+{outlook_base:.1f}: Base risk from delivery outlook '{outlook}'"]

    severity_sum = sum(
        RISK_SEVERITY_PENALTY.get(risk.severity, 7.0) for risk in risk_result.schedule_risks
    )
    capped_severity_points = min(35.0, severity_sum)
    if capped_severity_points > 0:
        risk_points += capped_severity_points
        factors.append(
            f"+{capped_severity_points:.1f}: Severity impact from {len(risk_result.schedule_risks)} schedule risk(s)"
        )

    gap_points = min(15.0, len(risk_result.dependency_gaps) * 5.0)
    if gap_points > 0:
        risk_points += gap_points
        factors.append(
            f"+{gap_points:.1f}: {len(risk_result.dependency_gaps)} unresolved dependency gap(s)"
        )

    slipped_count = len(risk_result.delivery_forecast.explicit_missed_or_slipped_deadlines)
    slipped_points = min(15.0, slipped_count * 5.0)
    if slipped_points > 0:
        risk_points += slipped_points
        factors.append(
            f"+{slipped_points:.1f}: {slipped_count} explicit missed or slipped deadline(s)"
        )

    if scope_result is not None:
        delayed_milestones = sum(
            1 for milestone in scope_result.milestones if milestone.completion_status == "delayed"
        )
        delayed_points = min(10.0, delayed_milestones * 5.0)
        if delayed_points > 0:
            risk_points += delayed_points
            factors.append(
                f"+{delayed_points:.1f}: {delayed_milestones} delayed milestone(s) in scope"
            )

    clamped_risk = round(max(0.0, min(100.0, risk_points)), 1)
    timeline_health = round(100.0 - clamped_risk, 1)
    return DimensionScore(
        dimension_name="timeline_risk",
        score=clamped_risk,
        normalized_health_contribution=timeline_health,
        weight=weight,
        status="calculated",
        explanation=(
            f"Timeline risk scored {clamped_risk:.1f}/100 (higher = greater schedule risk; "
            f"converted to {timeline_health:.1f}/100 positive timeline health contribution)."
        ),
        factors=factors,
        source_documents=risk_result.source_documents,
    )


def count_project_blockers(
    blocker_result: BlockerActionResult | None,
    penalty_per_blocker: float = 15.0,
    weight: float = 0.20,
) -> tuple[DimensionScore, int, int, int, int]:
    if blocker_result is None or blocker_result.status == "insufficient_information":
        return (
            DimensionScore(
                dimension_name="blocker_count",
                score=None,
                raw_count=None,
                normalized_health_contribution=None,
                weight=weight,
                status="insufficient_data",
                explanation="Insufficient blocker data available. Run Blocker & Action Identification first.",
                factors=[],
                source_documents=blocker_result.source_documents if blocker_result else [],
            ),
            0,
            0,
            0,
            0,
        )

    unique_blockers = _deduplicate_blockers(blocker_result.unresolved_blockers)
    open_blocker_count = len(unique_blockers)

    blocker_titles_norm = [_normalize_label(item.blocker_title) for item in unique_blockers]
    blocked_tasks = 0
    for action in blocker_result.assigned_action_items:
        if action.status != "Blocked":
            continue
        action_norm = _normalize_label(
            f"{action.action_description} {action.related_task or ''}"
        )
        matches_existing_blocker = any(
            SequenceMatcher(None, action_norm, b_norm).ratio() >= 0.75
            for b_norm in blocker_titles_norm
        )
        if not matches_existing_blocker:
            blocked_tasks += 1

    total_blockers = open_blocker_count + blocked_tasks
    pending_decisions_count = len(blocker_result.pending_decisions)
    resolved_count = 0

    blocker_health = round(max(0.0, 100.0 - (total_blockers * penalty_per_blocker)), 1)
    factors = [
        f"{open_blocker_count} unique unresolved blocker(s) detected",
        f"{blocked_tasks} additional blocked task(s) from action items",
        f"{pending_decisions_count} pending decision(s) tracked separately (not counted as blockers)",
        f"Health impact formula: max(0, 100 - {total_blockers} * {penalty_per_blocker:.1f}) = {blocker_health:.1f}/100",
    ]
    dimension = DimensionScore(
        dimension_name="blocker_count",
        score=blocker_health,
        raw_count=total_blockers,
        normalized_health_contribution=blocker_health,
        weight=weight,
        status="calculated",
        explanation=f"Identified {total_blockers} active blocker(s) after deduplication ({open_blocker_count} open blockers, {blocked_tasks} blocked tasks).",
        factors=factors,
        source_documents=blocker_result.source_documents,
    )
    return dimension, open_blocker_count, resolved_count, blocked_tasks, pending_decisions_count


def _classify_health_category(score: float, config: AppConfig) -> HealthCategory:
    if score >= config.health_threshold_healthy:
        return "Healthy"
    if score >= config.health_threshold_needs_attention:
        return "Needs Attention"
    if score >= config.health_threshold_at_risk:
        return "At Risk"
    return "Critical"


def calculate_project_health(
    scope_result: ScopeExtractionResult | None,
    risk_result: RiskForecastResult | None,
    blocker_result: BlockerActionResult | None,
    config: AppConfig,
    project_id: str = "default_project",
    source_document_ids: list[str] | None = None,
    source_documents: list[str] | None = None,
    input_signature: str = "",
) -> HealthAssessment:
    if config.health_blocker_penalty_per_item <= 0:
        raise HealthScoringError("Blocker penalty per item must be positive.")

    scope_dim = calculate_scope_clarity(scope_result, weight=config.health_weight_scope)
    timeline_dim = calculate_timeline_risk(
        risk_result,
        scope_result=scope_result,
        weight=config.health_weight_timeline,
    )
    (
        blocker_dim,
        open_blocker_count,
        resolved_blocker_count,
        blocked_task_count,
        pending_decision_count,
    ) = count_project_blockers(
        blocker_result,
        penalty_per_blocker=config.health_blocker_penalty_per_item,
        weight=config.health_weight_blockers,
    )

    dimensions = [scope_dim, timeline_dim, blocker_dim]
    available_dims = [dim for dim in dimensions if dim.status == "calculated"]
    missing_dims = [dim for dim in dimensions if dim.status == "insufficient_data"]

    missing_information: list[str] = []
    for dim in missing_dims:
        missing_information.append(dim.explanation)
    if scope_result is not None:
        missing_information.extend(scope_result.missing_information)
    if risk_result is not None:
        missing_information.extend(risk_result.missing_information)
    if blocker_result is not None:
        missing_information.extend(blocker_result.missing_information)
    dedup_missing = list(dict.fromkeys(item for item in missing_information if item.strip()))

    formula_description = (
        f"Overall Health = ({config.health_weight_scope:.2f} * Scope Clarity) + "
        f"({config.health_weight_timeline:.2f} * (100 - Timeline Risk)) + "
        f"({config.health_weight_blockers:.2f} * max(0, 100 - Blocker Count * {config.health_blocker_penalty_per_item:.1f})). "
        f"Thresholds: Healthy >= {config.health_threshold_healthy:.0f}, "
        f"Needs Attention >= {config.health_threshold_needs_attention:.0f}, "
        f"At Risk >= {config.health_threshold_at_risk:.0f}, Critical < {config.health_threshold_at_risk:.0f}."
    )

    if not available_dims:
        overall_score: float | None = None
        health_category: HealthCategory = "Insufficient Data"
        is_partial = False
        main_reasons = [
            "No Milestone 2 scope, risk, or blocker assessments with sufficient evidence are available."
        ]
    elif missing_dims:
        weight_sum = sum(dim.weight for dim in available_dims)
        weighted_total = sum(
            (dim.normalized_health_contribution or 0.0) * dim.weight
            for dim in available_dims
        )
        overall_score = round(weighted_total / weight_sum, 1) if weight_sum > 0 else None
        health_category = (
            _classify_health_category(overall_score, config)
            if overall_score is not None
            else "Insufficient Data"
        )
        is_partial = True
        main_reasons = [
            f"Partial assessment calculated across {len(available_dims)}/3 available dimensions; missing dimensions were excluded rather than treated as zero risk."
        ]
        main_reasons.extend(dim.explanation for dim in available_dims)
    else:
        weighted_total = sum(
            (dim.normalized_health_contribution or 0.0) * dim.weight
            for dim in available_dims
        )
        overall_score = round(weighted_total, 1)
        health_category = _classify_health_category(overall_score, config)
        is_partial = False
        main_reasons = [dim.explanation for dim in available_dims]

    combined_doc_names = sorted(
        set(source_documents or [])
        | set(scope_dim.source_documents)
        | set(timeline_dim.source_documents)
        | set(blocker_dim.source_documents)
    )
    calculated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sig = input_signature or hashlib.sha256(
        json.dumps(
            {
                "overall": overall_score,
                "scope": scope_dim.score,
                "timeline": timeline_dim.score,
                "blockers": blocker_dim.raw_count,
                "docs": combined_doc_names,
                "calculated_at": calculated_at,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:24]

    return HealthAssessment(
        assessment_id=f"health_{sig[:16]}",
        project_id=project_id,
        overall_health_score=overall_score,
        health_category=health_category,
        is_partial_assessment=is_partial,
        scope_clarity_score=scope_dim.score,
        timeline_risk_score=timeline_dim.score,
        blocker_count=blocker_dim.raw_count,
        open_blocker_count=open_blocker_count,
        resolved_blocker_count=resolved_blocker_count,
        blocked_task_count=blocked_task_count,
        pending_decision_count=pending_decision_count,
        dimensions=dimensions,
        formula_description=formula_description,
        main_reasons=main_reasons,
        missing_information=dedup_missing,
        source_document_ids=sorted(set(source_document_ids or [])),
        source_documents=combined_doc_names,
        input_signature=sig,
        calculated_at=calculated_at,
    )


def _build_input_signature(
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    config: AppConfig,
    project_id: str,
) -> tuple[str, list[str], list[str]]:
    indexed_docs = vector_store.list_documents(uploads_dir=config.uploads_dir)
    doc_ids = [doc.document_id for doc in indexed_docs]
    doc_names = [doc.file_name for doc in indexed_docs]

    agent_markers: dict[str, dict[str, str]] = {}
    for agent_type in ("scope_extraction", "risk_forecasting", "blocker_action"):
        latest = agent_store.get_latest_run(agent_type, project_id=project_id)
        if latest is not None:
            output_hash = hashlib.sha256(
                json.dumps(latest.structured_output, sort_keys=True).encode("utf-8")
            ).hexdigest()[:16]
            agent_markers[agent_type] = {
                "run_id": latest.run_id,
                "executed_at": latest.executed_at,
                "status": latest.processing_status,
                "output_hash": output_hash,
            }

    signature_payload = json.dumps(
        {
            "docs": sorted((doc.document_id, doc.file_hash) for doc in indexed_docs),
            "agents": agent_markers,
            "weights": [
                config.health_weight_scope,
                config.health_weight_timeline,
                config.health_weight_blockers,
                config.health_blocker_penalty_per_item,
            ],
            "thresholds": [
                config.health_threshold_healthy,
                config.health_threshold_needs_attention,
                config.health_threshold_at_risk,
            ],
        },
        sort_keys=True,
    )
    signature = hashlib.sha256(signature_payload.encode("utf-8")).hexdigest()[:24]
    return signature, doc_ids, doc_names


def refresh_project_health(
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
    config: AppConfig,
    project_id: str = "default_project",
    force_recalculate: bool = False,
) -> HealthAssessment:
    input_signature, doc_ids, doc_names = _build_input_signature(
        vector_store=vector_store,
        agent_store=agent_store,
        config=config,
        project_id=project_id,
    )

    if not force_recalculate:
        latest_saved = milestone3_store.get_latest_health_assessment(project_id=project_id)
        if latest_saved is not None and latest_saved.input_signature == input_signature:
            return latest_saved

    if not doc_ids:
        assessment = calculate_project_health(
            scope_result=None,
            risk_result=None,
            blocker_result=None,
            config=config,
            project_id=project_id,
            source_document_ids=[],
            source_documents=[],
            input_signature=input_signature,
        )
        return milestone3_store.save_health_assessment(assessment)

    scope_run = agent_store.get_latest_run("scope_extraction", project_id=project_id)
    risk_run = agent_store.get_latest_run("risk_forecasting", project_id=project_id)
    blocker_run = agent_store.get_latest_run("blocker_action", project_id=project_id)

    scope_result = (
        ScopeExtractionResult.model_validate(scope_run.structured_output)
        if scope_run is not None and scope_run.processing_status != "failed" and scope_run.structured_output
        else None
    )
    risk_result = (
        RiskForecastResult.model_validate(risk_run.structured_output)
        if risk_run is not None and risk_run.processing_status != "failed" and risk_run.structured_output
        else None
    )
    blocker_result = (
        BlockerActionResult.model_validate(blocker_run.structured_output)
        if blocker_run is not None and blocker_run.processing_status != "failed" and blocker_run.structured_output
        else None
    )

    assessment = calculate_project_health(
        scope_result=scope_result,
        risk_result=risk_result,
        blocker_result=blocker_result,
        config=config,
        project_id=project_id,
        source_document_ids=doc_ids,
        source_documents=doc_names,
        input_signature=input_signature,
    )
    return milestone3_store.save_health_assessment(assessment)


def find_stale_agent_documents(
    indexed_documents: list[IndexedDocumentSummary],
    agent_store: AgentResultStore,
    project_id: str = "default_project",
) -> dict[str, list[str]]:
    if not indexed_documents:
        return {}

    agent_labels = (
        ("scope_extraction", "Scope & Deliverable Extraction"),
        ("risk_forecasting", "Risk Detection & Delivery Forecasting"),
        ("blocker_action", "Blocker & Action Identification"),
    )
    stale_by_agent: dict[str, list[str]] = {}
    for agent_type, label in agent_labels:
        latest = agent_store.get_latest_run(agent_type, project_id=project_id)
        if latest is None or latest.processing_status == "failed":
            stale_by_agent[label] = [doc.file_name for doc in indexed_documents]
            continue
        analyzed_ids = set(latest.source_document_ids)
        missing_names = [
            doc.file_name
            for doc in indexed_documents
            if doc.document_id not in analyzed_ids
        ]
        if missing_names:
            stale_by_agent[label] = missing_names
    return stale_by_agent
