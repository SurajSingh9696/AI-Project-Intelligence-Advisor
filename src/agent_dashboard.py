import pandas as pd
import streamlit as st

from src.agent_models import (
    AgentRunRecord,
    BlockerActionResult,
    RiskForecastResult,
    ScopeExtractionResult,
    SourceReference,
)
from src.agent_store import AgentResultStore
from src.agents.blocker_action_agent import analyze_blockers_and_actions
from src.agents.risk_detection_agent import identify_project_risks
from src.agents.scope_extraction_agent import extract_project_scope
from src.config import AppConfig, has_llm_credentials
from src.exceptions import PipelineError
from src.llm_client import StructuredLLMClient
from src.models import IndexedDocumentSummary
from src.retrieval_service import RetrievalService


def _render_source_references(references: list[SourceReference], heading: str = "Source evidence") -> None:
    if not references:
        return
    with st.expander(f"{heading} ({len(references)})", icon=":material/fact_check:"):
        for reference in references:
            location_parts = [reference.file_name, reference.file_type, reference.source_location]
            if (
                reference.page_number is not None
                and f"Page {reference.page_number}" not in reference.source_location
            ):
                location_parts.append(f"Page {reference.page_number}")
            if reference.source_date:
                location_parts.append(f"Date: {reference.source_date}")
            location_parts.append(f"Chunk ID: {reference.chunk_id}")
            st.caption(" | ".join(location_parts))
            st.write(reference.evidence_excerpt)


def _render_status_badge(status_value: str | None) -> None:
    if status_value == "completed":
        st.badge("Completed", icon=":material/check_circle:", color="green")
    elif status_value == "insufficient_information":
        st.badge("Insufficient information", icon=":material/warning:", color="orange")
    elif status_value == "failed":
        st.badge("Failed", icon=":material/error:", color="red")
    else:
        st.badge("Waiting", icon=":material/schedule:", color="gray")


def _render_scope_section(
    saved_record: AgentRunRecord | None,
    indexed_document_ids: set[str],
    run_clicked: bool,
) -> None:
    if run_clicked:
        return
    if saved_record is None:
        st.info(
            "Waiting to run. Click 'Run scope extraction' to extract project goals, deliverables, milestones, timelines, and responsibilities.",
            icon=":material/info:",
        )
        return

    if saved_record.processing_status == "failed":
        st.error(
            saved_record.error_message or "Scope extraction failed during the last run.",
            icon=":material/error:",
        )
        return

    result = ScopeExtractionResult.model_validate(saved_record.structured_output)
    st.caption(
        f"Last run: `{saved_record.executed_at}` | Model: `{saved_record.model_identifier}` | "
        f"Sources analyzed: {', '.join(saved_record.source_document_names) or 'None'}"
    )
    if indexed_document_ids and set(saved_record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since this run. Refresh the agent to analyze the latest corpus.")

    if result.status == "insufficient_information":
        st.warning(result.project_overview, icon=":material/warning:")
    else:
        with st.container(border=True):
            st.markdown("**Project overview**")
            st.write(result.project_overview)

    if result.project_goals or result.objectives:
        st.markdown("**Project goals and objectives**")
        for goal in [*result.project_goals, *result.objectives]:
            with st.container(border=True):
                origin_label = "Documented" if goal.origin == "documented" else "Inferred"
                st.markdown(f"**{goal.title}** (`{goal.goal_type}` | `{origin_label}`)")
                st.write(goal.description)
                _render_source_references(goal.source_references)

    if result.deliverables:
        st.markdown("**Deliverables**")
        deliverable_rows = [
            {
                "Deliverable": item.name,
                "Category": item.category,
                "Description": item.description,
                "Source document": item.source_document,
            }
            for item in result.deliverables
        ]
        st.dataframe(pd.DataFrame(deliverable_rows), hide_index=True)
        for item in result.deliverables:
            _render_source_references(
                item.source_references,
                heading=f"Evidence: {item.name}",
            )

    if result.milestones:
        st.markdown("**Milestones**")
        milestone_rows = [
            {
                "Milestone": item.milestone_name,
                "Objective": item.objective,
                "Start date": item.start_date or "Not stated",
                "End date": item.end_date or "Not stated",
                "Duration": item.estimated_duration or "Not stated",
                "Status": item.completion_status,
                "Explicitly completed": "Yes" if item.is_explicitly_completed else "No",
            }
            for item in result.milestones
        ]
        st.dataframe(pd.DataFrame(milestone_rows), hide_index=True)
        for item in result.milestones:
            if item.planned_activities or item.dependencies:
                with st.expander(f"Details: {item.milestone_name}"):
                    if item.planned_activities:
                        st.write("Planned activities:", ", ".join(item.planned_activities))
                    if item.dependencies:
                        st.write("Dependencies:", ", ".join(item.dependencies))
                    _render_source_references(item.source_references)

    if result.timelines:
        st.markdown("**Timelines and deadlines**")
        timeline_rows = [
            {
                "Event or deadline": item.event_or_deadline,
                "Type": item.timeline_type,
                "Date / Duration": item.date_or_duration_text,
                "Ambiguous": "Yes" if item.is_ambiguous else "No",
                "Clarification": item.clarification_note or "-",
            }
            for item in result.timelines
        ]
        st.dataframe(pd.DataFrame(timeline_rows), hide_index=True)

    if result.responsibilities:
        st.markdown("**Responsibilities**")
        resp_rows = [
            {
                "Owner": item.owner,
                "Team": item.assigned_team or "-",
                "Assigned item": item.assigned_item,
                "Responsibility": item.role_or_responsibility,
                "Ownership status": item.ownership_status,
            }
            for item in result.responsibilities
        ]
        st.dataframe(pd.DataFrame(resp_rows), hide_index=True)

    if result.missing_information:
        st.markdown("**Missing or unavailable scope information**")
        for gap_text in result.missing_information:
            st.warning(gap_text, icon=":material/help:")

    if result.source_documents:
        st.caption(f"Cited source documents: {', '.join(result.source_documents)}")
    _render_source_references(result.supporting_evidence, heading="All supporting scope evidence")


def _render_risk_section(
    saved_record: AgentRunRecord | None,
    indexed_document_ids: set[str],
    run_clicked: bool,
) -> None:
    if run_clicked:
        return
    if saved_record is None:
        st.info(
            "Waiting to run. Click 'Run risk & forecast analysis' to detect schedule risks, dependency gaps, delivery challenges, and generate a grounded delivery outlook.",
            icon=":material/info:",
        )
        return

    if saved_record.processing_status == "failed":
        st.error(
            saved_record.error_message or "Risk detection failed during the last run.",
            icon=":material/error:",
        )
        return

    result = RiskForecastResult.model_validate(saved_record.structured_output)
    st.caption(
        f"Last run: `{saved_record.executed_at}` | Model: `{saved_record.model_identifier}` | "
        f"Sources analyzed: {', '.join(saved_record.source_document_names) or 'None'}"
    )
    if indexed_document_ids and set(saved_record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since this run. Refresh the agent to analyze the latest corpus.")

    forecast = result.delivery_forecast
    with st.container(border=True):
        st.markdown("**Delivery outlook**")
        outlook_cols = st.columns([1, 2], vertical_alignment="center")
        with outlook_cols[0]:
            st.metric("Forecast category", value=forecast.outlook, border=True)
            if forecast.predicted_delivery_date:
                st.caption(f"Documented target date: `{forecast.predicted_delivery_date}`")
        with outlook_cols[1]:
            st.write(forecast.rationale)
            if forecast.forecast_basis_signals:
                st.caption("Basis signals: " + " | ".join(forecast.forecast_basis_signals))
            if forecast.missing_forecast_inputs:
                st.caption("Missing inputs: " + ", ".join(forecast.missing_forecast_inputs))

    with st.container(border=True):
        st.markdown("**Risk assessment summary**")
        st.write(result.summary)

    if result.schedule_risks:
        st.markdown("**Identified schedule and delivery risks**")
        for risk in result.schedule_risks:
            with st.container(border=True):
                origin_badge = (
                    ":blue-badge[Documented Risk]"
                    if risk.origin == "documented"
                    else ":orange-badge[Inferred Risk]"
                )
                st.markdown(f"**{risk.risk_title}** — {origin_badge}")
                st.caption(
                    f"Category: `{risk.category}` | Likelihood: `{risk.likelihood}` | "
                    f"Impact: `{risk.impact}` | Severity: `{risk.severity}` | Source: `{risk.source_document}`"
                )
                st.write(risk.description)
                st.write(f"Potential consequences: {risk.potential_consequences}")
                st.info(
                    f"AI Recommendation (not an approved project decision): {risk.recommended_mitigation}",
                    icon=":material/lightbulb:",
                )
                _render_source_references(risk.source_references)

    if result.dependency_gaps:
        st.markdown("**Dependency gaps**")
        gap_rows = [
            {
                "Task / Deliverable": gap.related_task_or_deliverable,
                "Gap type": gap.gap_type,
                "Origin": gap.origin,
                "Owner": gap.responsible_person or "Unassigned",
                "Description": gap.dependency_description,
                "Potential impact": gap.potential_impact,
                "Recommended next action": gap.recommended_next_action,
            }
            for gap in result.dependency_gaps
        ]
        st.dataframe(pd.DataFrame(gap_rows), hide_index=True)
        for gap in result.dependency_gaps:
            _render_source_references(
                gap.source_references,
                heading=f"Dependency evidence: {gap.related_task_or_deliverable}",
            )

    if result.delivery_challenges:
        st.markdown("**Delivery challenges**")
        for challenge in result.delivery_challenges:
            with st.container(border=True):
                origin_label = "Documented" if challenge.origin == "documented" else "Inferred"
                st.markdown(
                    f"**{challenge.challenge_title}** (`{challenge.challenge_category}` | `{origin_label}`)"
                )
                st.write(challenge.description)
                _render_source_references(challenge.source_references)

    if result.missing_information:
        st.markdown("**Missing risk information**")
        for item in result.missing_information:
            st.warning(item, icon=":material/help:")


def _render_blocker_action_section(
    saved_record: AgentRunRecord | None,
    indexed_document_ids: set[str],
    run_clicked: bool,
) -> None:
    if run_clicked:
        return
    if saved_record is None:
        st.info(
            "Waiting to run. Click 'Run blocker & action extraction' to identify pending decisions, unresolved blockers, and action items.",
            icon=":material/info:",
        )
        return

    if saved_record.processing_status == "failed":
        st.error(
            saved_record.error_message or "Blocker and action extraction failed during the last run.",
            icon=":material/error:",
        )
        return

    result = BlockerActionResult.model_validate(saved_record.structured_output)
    st.caption(
        f"Last run: `{saved_record.executed_at}` | Model: `{saved_record.model_identifier}` | "
        f"Duplicates merged: `{result.duplicate_actions_merged_count}` | "
        f"Sources analyzed: {', '.join(saved_record.source_document_names) or 'None'}"
    )
    if indexed_document_ids and set(saved_record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since this run. Refresh the agent to analyze the latest corpus.")

    with st.container(border=True):
        st.markdown("**Blockers and actions summary**")
        st.write(result.summary)

    if result.pending_decisions:
        st.markdown("**Pending or unclear decisions**")
        for decision in result.pending_decisions:
            with st.container(border=True):
                st.markdown(
                    f"**{decision.decision_description}** (`{decision.decision_status}` | `{decision.related_project_area}`)"
                )
                st.write(f"Context: {decision.context}")
                st.write(f"Pending reason: {decision.pending_reason}")
                st.caption(
                    f"Owner: {decision.responsible_person or 'Unassigned'} | Source: `{decision.source_document}`"
                )
                _render_source_references(decision.source_references)

    if result.resolved_decisions:
        with st.expander(
            f"Already resolved decisions ({len(result.resolved_decisions)})",
            icon=":material/task_alt:",
        ):
            for resolved in result.resolved_decisions:
                st.write(f"- {resolved.decision_description} (`{resolved.source_document}`)")
                _render_source_references(resolved.source_references)

    if result.unresolved_blockers:
        st.markdown("**Unresolved blockers**")
        for blocker in result.unresolved_blockers:
            with st.container(border=True):
                st.markdown(
                    f"**{blocker.blocker_title}** (`{blocker.category}` | Status: `{blocker.current_status}`)"
                )
                st.write(blocker.description)
                st.caption(
                    f"Related task/milestone: {blocker.related_task_or_milestone} | "
                    f"Owner: {blocker.responsible_person or 'Unknown'} | "
                    f"Source: `{blocker.source_document}`"
                )
                st.write(f"Impact: {blocker.impact}")
                _render_source_references(blocker.source_references)

    assigned_items = [
        item for item in result.assigned_action_items if item.assigned_person is not None
    ]
    unassigned_items = [
        item for item in result.assigned_action_items if item.assigned_person is None
    ]

    if assigned_items:
        st.markdown("**Assigned action items**")
        assigned_rows = [
            {
                "Action": item.action_description,
                "Owner": item.assigned_person,
                "Task": item.related_task or "-",
                "Milestone": item.related_milestone or "-",
                "Due date": item.due_date or "Missing",
                "Priority": item.priority,
                "Status": item.status,
                "Source date": item.source_date or "-",
                "Sources": ", ".join(item.source_documents),
            }
            for item in assigned_items
        ]
        st.dataframe(pd.DataFrame(assigned_rows), hide_index=True)

    if unassigned_items:
        st.markdown("**Unassigned action items**")
        unassigned_rows = [
            {
                "Action": item.action_description,
                "Owner": "Unassigned",
                "Task": item.related_task or "-",
                "Due date": item.due_date or "Missing",
                "Priority": item.priority,
                "Status": item.status,
                "Sources": ", ".join(item.source_documents),
            }
            for item in unassigned_items
        ]
        st.dataframe(pd.DataFrame(unassigned_rows), hide_index=True)

    for action in result.assigned_action_items:
        _render_source_references(
            action.source_references,
            heading=f"Action evidence: {action.action_description[:60]}",
        )

    if result.missing_information:
        st.markdown("**Missing blocker or action details**")
        for item in result.missing_information:
            st.warning(item, icon=":material/help:")


def render_agents_section(
    config: AppConfig,
    retrieval_service: RetrievalService,
    llm_client: StructuredLLMClient,
    agent_store: AgentResultStore,
    indexed_documents: list[IndexedDocumentSummary],
) -> None:
    st.space("small")
    st.header("Project Intelligence Agents", anchor=False, icon=":material/psychology:")
    st.caption(
        "Milestone 2: Analyze indexed documents through the Milestone 1 RAG pipeline to extract scope, "
        "detect schedule risks and dependency gaps, forecast delivery outlook, and identify blockers and action items."
    )

    credentials_ready = has_llm_credentials(config)
    with st.container(border=True):
        st.caption(
            f"Configured LLM provider: `{config.llm_provider}` | Model: `{config.llm_model}` | "
            f"Agent retrieval top-K per query: `{config.agent_retrieval_top_k}`"
        )
        if not credentials_ready:
            st.warning(
                f"LLM credentials are not configured for provider '{config.llm_provider}'. "
                "Add LLM_API_KEY (or GEMINI_API_KEY / OPENAI_API_KEY) to .env.local or .env, or set LLM_PROVIDER=ollama for local inference.",
                icon=":material/key:",
            )

    scope_options: dict[str, str | None] = {"All indexed documents": None}
    for doc in indexed_documents:
        scope_options[f"{doc.file_name} ({doc.file_type}) [{doc.document_id}]"] = doc.document_id

    selected_scope_label = st.selectbox(
        "Agent analysis document scope",
        options=list(scope_options.keys()),
        key="agent_scope_select",
        disabled=not indexed_documents,
    )
    selected_document_id = scope_options[selected_scope_label] if indexed_documents else None
    indexed_document_ids = {doc.document_id for doc in indexed_documents}

    try:
        latest_scope_run = agent_store.get_latest_run("scope_extraction")
        latest_risk_run = agent_store.get_latest_run("risk_forecasting")
        latest_blocker_run = agent_store.get_latest_run("blocker_action")
    except PipelineError as error:
        st.error(str(error), icon=":material/error:")
        return

    scope_tab, risk_tab, blocker_tab = st.tabs(
        [
            "Scope and Deliverables",
            "Risk Detection and Forecasting",
            "Blockers and Action Items",
        ]
    )

    with scope_tab:
        header_cols = st.columns([2, 1], vertical_alignment="center")
        with header_cols[0]:
            _render_status_badge(
                latest_scope_run.processing_status if latest_scope_run else None
            )
        with header_cols[1]:
            scope_button_label = (
                "Refresh scope extraction" if latest_scope_run else "Run scope extraction"
            )
            run_scope_clicked = st.button(
                scope_button_label,
                type="primary",
                icon=":material/play_arrow:",
                key="run_scope_agent_btn",
                disabled=not indexed_documents,
            )

        if run_scope_clicked:
            with st.status("Running Scope and Deliverable Extraction Agent...", expanded=True) as status_box:
                try:
                    status_box.write("Retrieving scope, milestone, and responsibility evidence via RAG...")
                    result, _ = extract_project_scope(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(
                        label=f"Scope extraction {result.status}",
                        state="complete",
                        expanded=False,
                    )
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="Scope extraction failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")

        _render_scope_section(latest_scope_run, indexed_document_ids, run_scope_clicked)

    with risk_tab:
        header_cols = st.columns([2, 1], vertical_alignment="center")
        with header_cols[0]:
            _render_status_badge(
                latest_risk_run.processing_status if latest_risk_run else None
            )
        with header_cols[1]:
            risk_button_label = (
                "Refresh risk & forecast analysis"
                if latest_risk_run
                else "Run risk & forecast analysis"
            )
            run_risk_clicked = st.button(
                risk_button_label,
                type="primary",
                icon=":material/play_arrow:",
                key="run_risk_agent_btn",
                disabled=not indexed_documents,
            )

        if run_risk_clicked:
            with st.status("Running Risk Detection and Delivery Forecasting Agent...", expanded=True) as status_box:
                try:
                    status_box.write("Retrieving schedule risk, dependency, and milestone status evidence via RAG...")
                    result, _ = identify_project_risks(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(
                        label=f"Risk & forecast analysis {result.status}",
                        state="complete",
                        expanded=False,
                    )
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="Risk & forecast analysis failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")

        _render_risk_section(latest_risk_run, indexed_document_ids, run_risk_clicked)

    with blocker_tab:
        header_cols = st.columns([2, 1], vertical_alignment="center")
        with header_cols[0]:
            _render_status_badge(
                latest_blocker_run.processing_status if latest_blocker_run else None
            )
        with header_cols[1]:
            blocker_button_label = (
                "Refresh blocker & action extraction"
                if latest_blocker_run
                else "Run blocker & action extraction"
            )
            run_blocker_clicked = st.button(
                blocker_button_label,
                type="primary",
                icon=":material/play_arrow:",
                key="run_blocker_agent_btn",
                disabled=not indexed_documents,
            )

        if run_blocker_clicked:
            with st.status("Running Blocker and Action Item Identification Agent...", expanded=True) as status_box:
                try:
                    status_box.write("Retrieving pending decisions, blockers, and action items via RAG...")
                    result, _ = analyze_blockers_and_actions(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(
                        label=f"Blocker & action extraction {result.status}",
                        state="complete",
                        expanded=False,
                    )
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="Blocker & action extraction failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")

        _render_blocker_action_section(
            latest_blocker_run, indexed_document_ids, run_blocker_clicked
        )
