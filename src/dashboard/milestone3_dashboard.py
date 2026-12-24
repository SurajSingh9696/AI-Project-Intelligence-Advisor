from datetime import date, datetime, timezone

import pandas as pd
import streamlit as st

from src.agent_models import (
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
from src.documentation_generation.doc_exporter import (
    ExportFormat,
    export_generated_document,
)
from src.documentation_generation.doc_generator import (
    generate_action_item_list,
    generate_project_risk_register,
    generate_user_stories,
)
from src.exceptions import PipelineError
from src.llm_client import StructuredLLMClient
from src.milestone3_models import (
    ActionItemListDocument,
    ConversationTurn,
    GeneratedDocumentRecord,
    HealthAssessment,
    RiskRegisterDocument,
    UserStoryDocument,
)
from src.milestone3_store import Milestone3Store
from src.models import IndexedDocumentSummary
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore
from src.conversational_assistant.assistant import answer_project_question
from src.health_scoring.health_calculator import (
    find_stale_agent_documents,
    refresh_project_health,
)

SUGGESTED_QUESTIONS = [
    "Are we on track?",
    "What are our biggest risks?",
    "Which blockers need immediate attention?",
    "What deliverables are still pending?",
    "What actions should be prioritized?",
]


def _render_citations(references: list[SourceReference], label: str = "Source evidence") -> None:
    if not references:
        return
    with st.expander(f"{label} ({len(references)})", icon=":material/fact_check:"):
        for reference in references:
            parts = [reference.file_name, reference.file_type, reference.source_location]
            if (
                reference.page_number is not None
                and f"Page {reference.page_number}" not in reference.source_location
            ):
                parts.append(f"Page {reference.page_number}")
            if reference.source_date:
                parts.append(f"Date: {reference.source_date}")
            parts.append(f"Chunk ID: {reference.chunk_id}")
            st.caption(" | ".join(parts))
            st.write(reference.evidence_excerpt)


def _render_export_controls(
    record: GeneratedDocumentRecord,
    config: AppConfig,
    key_prefix: str,
) -> None:
    if record.status == "failed" or not record.structured_output:
        return

    st.markdown("**Export generated document**")
    formats: list[tuple[ExportFormat, str]] = [
        ("markdown", "Export Markdown"),
        ("csv", "Export CSV"),
        ("docx", "Export DOCX"),
        ("pdf", "Export PDF"),
    ]
    with st.container(horizontal=True):
        for fmt, button_label in formats:
            try:
                file_bytes, file_name, mime_type = export_generated_document(
                    record=record,
                    export_format=fmt,
                    output_dir=config.effective_generated_docs_dir,
                )
                st.download_button(
                    label=button_label,
                    data=file_bytes,
                    file_name=file_name,
                    mime=mime_type,
                    key=f"{key_prefix}_dl_{fmt}",
                    icon=":material/download:",
                )
            except PipelineError as error:
                st.error(str(error), icon=":material/error:")


def _render_user_stories_view(
    record: GeneratedDocumentRecord | None,
    config: AppConfig,
    indexed_document_ids: set[str],
) -> None:
    if record is None:
        st.info(
            "No user stories generated yet. Click 'Generate user stories' to extract grounded user stories.",
            icon=":material/info:",
        )
        return
    if record.status == "failed":
        st.error(record.error_message or "User story generation failed.", icon=":material/error:")
        return

    doc = UserStoryDocument.model_validate(record.structured_output)
    st.caption(
        f"Generated: `{record.generated_at}` | Model: `{record.model_identifier}` | "
        f"Sources: {', '.join(doc.source_documents) or 'None'}"
    )
    if indexed_document_ids and set(record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since generation. Regenerate to reflect the latest corpus.")
    st.write(doc.summary)

    for story in doc.generated_user_stories:
        with st.container(border=True):
            st.markdown(f"**{story.story_id} — {story.related_deliverable}**")
            st.write(story.story_description)
            role_note = (
                f"{story.user_role} (Clarification Required)"
                if story.role_requires_clarification
                else story.user_role
            )
            st.caption(
                f"Role: `{role_note}` | Priority: `{story.priority}` | "
                f"Status: `{story.generation_status}` | Criteria: `{story.acceptance_criteria_status}` | "
                f"Source: `{story.source_document}`"
            )
            st.write(f"Business value: {story.business_value}")
            st.write(f"Related objective: {story.related_objective}")
            st.markdown("**Acceptance criteria**")
            for criterion in story.acceptance_criteria:
                st.write(f"- {criterion}")
            _render_citations(story.source_references)

    if doc.missing_information:
        st.markdown("**Missing information**")
        for item in doc.missing_information:
            st.warning(item, icon=":material/help:")

    _render_export_controls(record, config, key_prefix="user_stories")


def _render_risk_register_view(
    record: GeneratedDocumentRecord | None,
    config: AppConfig,
    indexed_document_ids: set[str],
) -> None:
    if record is None:
        st.info(
            "No risk register generated yet. Click 'Generate risk register' to build a grounded risk register.",
            icon=":material/info:",
        )
        return
    if record.status == "failed":
        st.error(record.error_message or "Risk register generation failed.", icon=":material/error:")
        return

    doc = RiskRegisterDocument.model_validate(record.structured_output)
    st.caption(
        f"Generated: `{record.generated_at}` | Model: `{record.model_identifier}` | "
        f"Duplicates merged: `{doc.duplicate_risks_merged_count}` | "
        f"Sources: {', '.join(doc.source_documents) or 'None'}"
    )
    if indexed_document_ids and set(record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since generation. Regenerate to reflect the latest corpus.")
    st.write(doc.summary)

    if doc.project_risk_register:
        rows = [
            {
                "Risk ID": entry.risk_id,
                "Title": entry.risk_title,
                "Category": entry.category,
                "Likelihood": entry.likelihood,
                "Impact": entry.impact,
                "Severity": entry.severity,
                "Origin": entry.source_origin,
                "Status": entry.risk_status,
                "Sources": ", ".join(entry.source_documents),
            }
            for entry in doc.project_risk_register
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True)

        for entry in doc.project_risk_register:
            with st.container(border=True):
                st.markdown(f"**{entry.risk_id} — {entry.risk_title}** (`{entry.severity}`)")
                st.write(entry.risk_description)
                st.write(f"Potential consequence: {entry.potential_consequence}")
                st.info(
                    f"AI Mitigation Recommendation: {entry.recommended_mitigation}",
                    icon=":material/lightbulb:",
                )
                contingency_prefix = (
                    "Suggested Contingency" if entry.contingency_is_recommendation else "Contingency"
                )
                st.caption(f"{contingency_prefix}: {entry.contingency_action}")
                _render_citations(entry.source_references)

    if doc.missing_information:
        st.markdown("**Missing risk information**")
        for item in doc.missing_information:
            st.warning(item, icon=":material/help:")

    _render_export_controls(record, config, key_prefix="risk_register")


def _render_action_items_view(
    record: GeneratedDocumentRecord | None,
    config: AppConfig,
    indexed_document_ids: set[str],
) -> None:
    if record is None:
        st.info(
            "No action item list generated yet. Click 'Generate action item list' to build a structured action plan.",
            icon=":material/info:",
        )
        return
    if record.status == "failed":
        st.error(record.error_message or "Action item generation failed.", icon=":material/error:")
        return

    doc = ActionItemListDocument.model_validate(record.structured_output)
    st.caption(
        f"Generated: `{record.generated_at}` | Model: `{record.model_identifier}` | "
        f"Duplicates merged: `{doc.duplicate_actions_merged_count}` | "
        f"Sources: {', '.join(doc.source_documents) or 'None'}"
    )
    if indexed_document_ids and set(record.source_document_ids) != indexed_document_ids:
        st.caption("Indexed documents have changed since generation. Regenerate to reflect the latest corpus.")
    st.write(doc.summary)

    if doc.action_item_list:
        rows = [
            {
                "Action ID": item.action_id,
                "Description": item.action_description,
                "Owner": item.assigned_person or "Unassigned",
                "Due Date": item.due_date or "Unknown",
                "Priority": item.priority,
                "Status": item.status,
                "Milestone": item.related_milestone or "-",
                "Deliverable": item.related_deliverable or "-",
                "Blocker": item.related_blocker or "-",
                "Sources": ", ".join(item.source_documents),
            }
            for item in doc.action_item_list
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True)

        for item in doc.action_item_list:
            _render_citations(
                item.source_references,
                label=f"Evidence: {item.action_id} — {item.action_description[:50]}",
            )

    if doc.missing_information:
        st.markdown("**Missing action item details**")
        for item in doc.missing_information:
            st.warning(item, icon=":material/help:")

    _render_export_controls(record, config, key_prefix="action_items")


def render_documentation_generation_section(
    config: AppConfig,
    retrieval_service: RetrievalService,
    llm_client: StructuredLLMClient,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
    indexed_documents: list[IndexedDocumentSummary],
) -> None:
    st.header("Documentation Generation Agent", anchor=False, icon=":material/article:")
    st.caption(
        "Generate structured User Stories, Risk Register, and Action Item Lists grounded in uploaded documents and Milestone 2 agent findings."
    )

    if not has_llm_credentials(config):
        st.warning(
            f"LLM credentials are not configured for provider '{config.llm_provider}'. "
            "Configure .env.local or .env to run document generation.",
            icon=":material/key:",
        )

    scope_options: dict[str, str | None] = {"All indexed documents": None}
    for doc in indexed_documents:
        scope_options[f"{doc.file_name} ({doc.file_type}) [{doc.document_id}]"] = doc.document_id

    selected_label = st.selectbox(
        "Documentation generation document scope",
        options=list(scope_options.keys()),
        key="doc_gen_scope_select",
        disabled=not indexed_documents,
    )
    selected_document_id = scope_options[selected_label] if indexed_documents else None

    indexed_document_ids = {doc.document_id for doc in indexed_documents}
    stories_record = milestone3_store.get_latest_generated_document("user_stories")
    risk_record = milestone3_store.get_latest_generated_document("risk_register")
    action_record = milestone3_store.get_latest_generated_document("action_items")

    stories_tab, risk_tab, actions_tab = st.tabs(
        ["User Stories", "Risk Register", "Structured Action Item List"]
    )

    with stories_tab:
        btn_label = "Regenerate user stories" if stories_record else "Generate user stories"
        if st.button(
            btn_label,
            type="primary",
            icon=":material/auto_stories:",
            key="gen_user_stories_btn",
            disabled=not indexed_documents,
        ):
            with st.status("Generating user stories...", expanded=True) as status_box:
                try:
                    status_box.write("Retrieving requirements and scope findings...")
                    generate_user_stories(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        milestone3_store=milestone3_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(label="User stories generated", state="complete", expanded=False)
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="User story generation failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")
        _render_user_stories_view(stories_record, config, indexed_document_ids)

    with risk_tab:
        btn_label = "Regenerate risk register" if risk_record else "Generate risk register"
        if st.button(
            btn_label,
            type="primary",
            icon=":material/warning:",
            key="gen_risk_register_btn",
            disabled=not indexed_documents,
        ):
            with st.status("Generating risk register...", expanded=True) as status_box:
                try:
                    status_box.write("Consolidating document risks and Milestone 2 risk findings...")
                    generate_project_risk_register(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        milestone3_store=milestone3_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(label="Risk register generated", state="complete", expanded=False)
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="Risk register generation failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")
        _render_risk_register_view(risk_record, config, indexed_document_ids)

    with actions_tab:
        btn_label = "Regenerate action item list" if action_record else "Generate action item list"
        if st.button(
            btn_label,
            type="primary",
            icon=":material/checklist:",
            key="gen_action_items_btn",
            disabled=not indexed_documents,
        ):
            with st.status("Generating structured action item list...", expanded=True) as status_box:
                try:
                    status_box.write("Retrieving blockers, milestones, and assigned actions...")
                    generate_action_item_list(
                        retrieval_service=retrieval_service,
                        llm_client=llm_client,
                        agent_store=agent_store,
                        milestone3_store=milestone3_store,
                        config=config,
                        document_id=selected_document_id,
                    )
                    status_box.update(label="Action item list generated", state="complete", expanded=False)
                    st.rerun()
                except PipelineError as error:
                    status_box.update(label="Action list generation failed", state="error", expanded=True)
                    st.error(str(error), icon=":material/error:")
        _render_action_items_view(action_record, config, indexed_document_ids)


def render_health_scoring_section(
    config: AppConfig,
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
) -> HealthAssessment | None:
    st.header("Project Health Scoring", anchor=False, icon=":material/health_and_safety:")
    st.caption(
        "Deterministic project health evaluation computed from Milestone 2 Scope Clarity, Timeline Risk, and Open Blocker Count."
    )

    force_refresh = st.button(
        "Recalculate project health",
        type="primary",
        icon=":material/refresh:",
        key="recalc_health_btn",
    )

    try:
        assessment = refresh_project_health(
            vector_store=vector_store,
            agent_store=agent_store,
            milestone3_store=milestone3_store,
            config=config,
            force_recalculate=force_refresh,
        )
    except PipelineError as error:
        st.error(str(error), icon=":material/error:")
        return None

    if assessment.health_category == "Insufficient Data":
        st.warning(
            "Insufficient data to compute an overall project health score. "
            "Upload documents and run Scope Extraction, Risk Detection, and Blocker & Action agents first.",
            icon=":material/warning:",
        )
    elif assessment.is_partial_assessment:
        st.warning(
            "Partial assessment: one or more required dimensions lack sufficient evidence and were excluded rather than treated as zero risk.",
            icon=":material/warning:",
        )

    overall_display = (
        f"{assessment.overall_health_score:.1f} / 100"
        if assessment.overall_health_score is not None
        else "Insufficient Data"
    )
    scope_display = (
        f"{assessment.scope_clarity_score:.1f} / 100"
        if assessment.scope_clarity_score is not None
        else "Insufficient Data"
    )
    timeline_display = (
        f"{assessment.timeline_risk_score:.1f} / 100"
        if assessment.timeline_risk_score is not None
        else "Insufficient Data"
    )
    blocker_display = (
        str(assessment.blocker_count)
        if assessment.blocker_count is not None
        else "Insufficient Data"
    )

    with st.container(horizontal=True):
        st.metric("Overall health score", value=overall_display, border=True)
        st.metric("Health category", value=assessment.health_category, border=True)
        st.metric("Scope clarity (0-100)", value=scope_display, border=True)
        st.metric("Timeline risk (0=low, 100=high)", value=timeline_display, border=True)
        st.metric("Active blockers", value=blocker_display, border=True)

    with st.container(border=True):
        st.markdown("**Health score explanation**")
        st.caption(
            f"Last calculated: `{assessment.calculated_at}` | "
            f"Sources: {', '.join(assessment.source_documents) or 'None'}"
        )
        st.write(assessment.formula_description)
        for reason in assessment.main_reasons:
            st.write(f"- {reason}")

    for dimension in assessment.dimensions:
        with st.container(border=True):
            dim_title = dimension.dimension_name.replace("_", " ").title()
            st.markdown(f"**{dim_title}** (`{dimension.status}` | Weight: `{dimension.weight:.0%}`)")
            st.write(dimension.explanation)
            if dimension.factors:
                for factor in dimension.factors:
                    st.caption(f"- {factor}")

    if assessment.missing_information:
        st.markdown("**Missing information affecting confidence**")
        for item in assessment.missing_information:
            st.warning(item, icon=":material/help:")

    history = milestone3_store.list_health_history(limit=10)
    if len(history) > 1:
        st.markdown("**Project health history**")
        history_rows = [
            {
                "Calculated (UTC)": entry.calculated_at,
                "Overall Score": (
                    f"{entry.overall_health_score:.1f}"
                    if entry.overall_health_score is not None
                    else "N/A"
                ),
                "Category": entry.health_category,
                "Scope Clarity": (
                    f"{entry.scope_clarity_score:.1f}"
                    if entry.scope_clarity_score is not None
                    else "N/A"
                ),
                "Timeline Risk": (
                    f"{entry.timeline_risk_score:.1f}"
                    if entry.timeline_risk_score is not None
                    else "N/A"
                ),
                "Blockers": str(entry.blocker_count) if entry.blocker_count is not None else "N/A",
                "Partial": "Yes" if entry.is_partial_assessment else "No",
            }
            for entry in history
        ]
        st.dataframe(pd.DataFrame(history_rows), hide_index=True)

    return assessment


def _render_conversation_turn(turn: ConversationTurn) -> None:
    with st.chat_message(turn.role):
        st.write(turn.content)
        if turn.role == "assistant":
            if turn.facts_from_documents:
                st.markdown("**Documented facts**")
                for fact in turn.facts_from_documents:
                    st.write(f"- {fact}")
            if turn.agent_findings_used:
                st.markdown("**Project intelligence findings used**")
                for finding in turn.agent_findings_used:
                    st.write(f"- {finding}")
            if turn.recommendations:
                st.markdown("**AI recommendations (not approved decisions)**")
                for rec in turn.recommendations:
                    st.info(rec, icon=":material/lightbulb:")
            if turn.missing_information:
                st.markdown("**Missing or uncertain details**")
                for gap in turn.missing_information:
                    st.warning(gap, icon=":material/help:")
            _render_citations(turn.source_references, label="Source references")


def _queue_suggested_question() -> None:
    chosen = st.session_state.get("assistant_suggested_pills")
    if chosen:
        st.session_state["assistant_pending_question"] = chosen
        st.session_state["assistant_suggested_pills"] = None


def render_conversational_assistant_section(
    config: AppConfig,
    retrieval_service: RetrievalService,
    llm_client: StructuredLLMClient,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
    indexed_documents: list[IndexedDocumentSummary],
) -> None:
    st.header("Conversational Project Intelligence Assistant", anchor=False, icon=":material/forum:")
    st.caption(
        "Ask natural-language project questions grounded in uploaded documents, Milestone 2 findings, and current health scores."
    )

    if not has_llm_credentials(config):
        st.warning(
            f"LLM credentials are not configured for provider '{config.llm_provider}'. "
            "Configure .env.local or .env to ask questions with live LLM answers.",
            icon=":material/key:",
        )

    controls_cols = st.columns([2, 1], vertical_alignment="bottom")
    scope_options: dict[str, str | None] = {"All indexed documents": None}
    for doc in indexed_documents:
        scope_options[f"{doc.file_name} ({doc.file_type}) [{doc.document_id}]"] = doc.document_id

    with controls_cols[0]:
        selected_label = st.selectbox(
            "Assistant document scope",
            options=list(scope_options.keys()),
            key="assistant_scope_select",
            disabled=not indexed_documents,
        )
    with controls_cols[1]:
        if st.button("Clear conversation", icon=":material/delete_sweep:", key="clear_chat_btn"):
            milestone3_store.clear_conversation()
            st.rerun()

    selected_document_id = scope_options[selected_label] if indexed_documents else None

    history = milestone3_store.get_conversation_history()
    st.pills(
        "Suggested project questions",
        options=SUGGESTED_QUESTIONS,
        key="assistant_suggested_pills",
        on_change=_queue_suggested_question,
    )

    for turn in history:
        _render_conversation_turn(turn)

    chat_question = st.chat_input(
        "Ask a project question (e.g., Are we on track? What are our biggest risks?)",
        key="assistant_chat_input",
    )

    pending_suggestion = st.session_state.pop("assistant_pending_question", None)
    submitted_question = chat_question or pending_suggestion
    if submitted_question:
        with st.status("Retrieving project evidence and generating grounded answer...", expanded=True) as status_box:
            try:
                answer_project_question(
                    user_question=submitted_question,
                    retrieval_service=retrieval_service,
                    llm_client=llm_client,
                    agent_store=agent_store,
                    milestone3_store=milestone3_store,
                    config=config,
                    document_id=selected_document_id,
                )
                status_box.update(label="Response ready", state="complete", expanded=False)
                st.rerun()
            except PipelineError as error:
                status_box.update(label="Could not answer question", state="error", expanded=True)
                st.error(str(error), icon=":material/error:")


def render_project_insights_dashboard(
    config: AppConfig,
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
    indexed_documents: list[IndexedDocumentSummary],
    retrieval_service: RetrievalService | None = None,
    llm_client: StructuredLLMClient | None = None,
) -> None:
    st.header("Project Insights and Risk Summary Dashboard", anchor=False, icon=":material/dashboard:")
    st.caption(
        "Consolidated executive view connected to live ChromaDB knowledge base, Milestone 2 agents, Milestone 3 health scoring, and generated documentation."
    )

    if not indexed_documents:
        st.info(
            "No project documents are indexed yet. Upload PDF, DOCX, CSV, or TXT files in 'Document Upload & Knowledge Base' to populate live project insights.",
            icon=":material/info:",
        )

    stale_map = find_stale_agent_documents(indexed_documents, agent_store)
    if indexed_documents and stale_map:
        pending_files = sorted({name for names in stale_map.values() for name in names})
        st.warning(
            f"Knowledge base updated: {', '.join(pending_files)} not yet included across all agent outputs ({len(stale_map)}/3 agent area(s) need refresh).",
            icon=":material/sync_problem:",
        )

    action_cols = st.columns([1.4, 1.2, 2], vertical_alignment="center")
    with action_cols[0]:
        refresh_all_clicked = st.button(
            "Refresh dashboard intelligence",
            type="primary",
            icon=":material/autorenew:",
            key="dashboard_refresh_all_btn",
            disabled=not indexed_documents or retrieval_service is None or llm_client is None,
        )
    with action_cols[1]:
        recalc_health_clicked = st.button(
            "Recalculate dashboard health",
            icon=":material/refresh:",
            key="dashboard_recalc_health_btn",
            disabled=not indexed_documents,
        )
    with action_cols[2]:
        if indexed_documents and not has_llm_credentials(config):
            st.caption(
                f"LLM credentials not configured for '{config.llm_provider}'; deterministic health recalculation works offline."
            )

    if refresh_all_clicked and retrieval_service is not None and llm_client is not None:
        with st.status("Refreshing Scope, Risk, Blocker, and Project Health...", expanded=True) as status_box:
            try:
                status_box.write("Running Scope and Deliverable Extraction Agent...")
                extract_project_scope(retrieval_service, llm_client, agent_store, config)
                status_box.write("Running Risk Detection and Delivery Forecasting Agent...")
                identify_project_risks(retrieval_service, llm_client, agent_store, config)
                status_box.write("Running Blocker and Action Item Identification Agent...")
                analyze_blockers_and_actions(retrieval_service, llm_client, agent_store, config)
                status_box.write("Recalculating deterministic project health score...")
                refresh_project_health(
                    vector_store=vector_store,
                    agent_store=agent_store,
                    milestone3_store=milestone3_store,
                    config=config,
                    force_recalculate=True,
                )
                status_box.update(
                    label="Dashboard intelligence refreshed",
                    state="complete",
                    expanded=False,
                )
                st.rerun()
            except PipelineError as error:
                status_box.update(label="Dashboard refresh failed", state="error", expanded=True)
                st.error(str(error), icon=":material/error:")

    try:
        health = refresh_project_health(
            vector_store=vector_store,
            agent_store=agent_store,
            milestone3_store=milestone3_store,
            config=config,
            force_recalculate=recalc_health_clicked,
        )
        scope_run = agent_store.get_latest_run("scope_extraction")
        risk_run = agent_store.get_latest_run("risk_forecasting")
        blocker_run = agent_store.get_latest_run("blocker_action")
    except PipelineError as error:
        st.error(f"Could not load dashboard metrics: {error}", icon=":material/error:")
        return

    scope_result = (
        ScopeExtractionResult.model_validate(scope_run.structured_output)
        if scope_run and scope_run.processing_status == "completed" and scope_run.structured_output
        else None
    )
    risk_result = (
        RiskForecastResult.model_validate(risk_run.structured_output)
        if risk_run and risk_run.processing_status == "completed" and risk_run.structured_output
        else None
    )
    blocker_result = (
        BlockerActionResult.model_validate(blocker_run.structured_output)
        if blocker_run and blocker_run.processing_status == "completed" and blocker_run.structured_output
        else None
    )

    with st.container(border=True):
        st.subheader("Project health summary", anchor=False)
        with st.container(horizontal=True):
            st.metric(
                "Overall health",
                value=f"{health.overall_health_score:.1f}/100" if health.overall_health_score is not None else "Insufficient Data",
                border=True,
            )
            st.metric("Category", value=health.health_category, border=True)
            st.metric(
                "Scope clarity",
                value=f"{health.scope_clarity_score:.1f}" if health.scope_clarity_score is not None else "Insufficient Data",
                border=True,
            )
            st.metric(
                "Timeline risk",
                value=f"{health.timeline_risk_score:.1f}" if health.timeline_risk_score is not None else "Insufficient Data",
                border=True,
            )
            st.metric(
                "Blocker count",
                value=str(health.blocker_count) if health.blocker_count is not None else "Insufficient Data",
                border=True,
            )

        calculated_dims = [dim for dim in health.dimensions if dim.status == "calculated"]
        if calculated_dims:
            dim_cols = st.columns(len(calculated_dims), gap="medium")
            for idx, dim in enumerate(calculated_dims):
                with dim_cols[idx]:
                    title = dim.dimension_name.replace("_", " ").title()
                    contrib = dim.normalized_health_contribution or 0.0
                    st.caption(f"{title} (Weight {dim.weight:.0%}): health contribution `{contrib:.1f}/100`")
                    st.progress(max(0, min(100, int(round(contrib)))))

        with st.expander("Health rationale, formula, and missing signals"):
            st.caption(f"Calculated (UTC): `{health.calculated_at}`")
            st.write(health.formula_description)
            for reason in health.main_reasons:
                st.write(f"- {reason}")
            for gap in health.missing_information:
                st.warning(gap, icon=":material/help:")

    with st.container(border=True):
        st.subheader("Extracted scope, deliverables, and milestone progress", anchor=False)
        st.write(f"**Project:** {config.app_name}")
        if scope_result is None:
            st.info("Scope overview is unavailable until Scope Extraction runs on indexed documents.")
            with st.container(horizontal=True):
                st.metric("Indexed documents", value=len(indexed_documents), border=True)
                st.metric("Objectives", value="Unavailable", border=True)
                st.metric("Deliverables", value="Unavailable", border=True)
                st.metric("Milestones completed", value="Unavailable", border=True)
        else:
            st.write(scope_result.project_overview)
            completed_milestones = sum(
                1 for item in scope_result.milestones if item.is_explicitly_completed
            )
            with st.container(horizontal=True):
                st.metric("Indexed documents", value=len(indexed_documents), border=True)
                st.metric("Objectives", value=len(scope_result.project_goals) + len(scope_result.objectives), border=True)
                st.metric("Deliverables", value=len(scope_result.deliverables), border=True)
                st.metric(
                    "Milestones completed",
                    value=f"{completed_milestones}/{len(scope_result.milestones)}" if scope_result.milestones else "Unavailable",
                    border=True,
                )

            scope_detail_cols = st.columns(2, gap="large")
            with scope_detail_cols[0]:
                st.markdown("**Key deliverables**")
                if scope_result.deliverables:
                    deliverable_rows = [
                        {
                            "Deliverable": item.name,
                            "Category": item.category,
                            "Source": item.source_document,
                        }
                        for item in scope_result.deliverables
                    ]
                    st.dataframe(pd.DataFrame(deliverable_rows), hide_index=True)
                else:
                    st.caption("No explicit deliverables extracted yet.")
            with scope_detail_cols[1]:
                st.markdown("**Milestone progress**")
                if scope_result.milestones:
                    milestone_rows = [
                        {
                            "Milestone": item.milestone_name,
                            "Planned End": item.end_date or "Not stated",
                            "Status": item.completion_status,
                            "Completed": "Yes" if item.is_explicitly_completed else "No",
                        }
                        for item in scope_result.milestones
                    ]
                    st.dataframe(pd.DataFrame(milestone_rows), hide_index=True)
                else:
                    st.caption("No milestones extracted yet.")

    summary_cols = st.columns(2, gap="large")
    with summary_cols[0]:
        with st.container(border=True):
            st.subheader("Risk summary", anchor=False)
            if risk_result is None:
                st.info("No risk findings stored yet.")
            else:
                st.caption(
                    f"Delivery outlook: `{risk_result.delivery_forecast.outlook}` — {risk_result.delivery_forecast.rationale}"
                )
                if risk_result.schedule_risks:
                    severity_order = ("Critical", "High", "Medium", "Low")
                    severity_counts = {
                        level: sum(1 for r in risk_result.schedule_risks if r.severity == level)
                        for level in severity_order
                    }
                    chart_df = pd.DataFrame(
                        {"Risks": [severity_counts[level] for level in severity_order]},
                        index=list(severity_order),
                    )
                    st.bar_chart(chart_df, height=160)
                    risk_rows = [
                        {
                            "Risk": risk.risk_title,
                            "Category": risk.category,
                            "Severity": risk.severity,
                            "Origin": risk.source_origin if hasattr(risk, "source_origin") else risk.origin,
                            "Mitigation (AI)": risk.recommended_mitigation,
                            "Source": risk.source_document,
                        }
                        for risk in risk_result.schedule_risks
                    ]
                    st.dataframe(pd.DataFrame(risk_rows), hide_index=True)
                    with st.expander("Supporting risk evidence"):
                        for risk in risk_result.schedule_risks:
                            st.markdown(f"**{risk.risk_title}** (`{risk.severity}`)")
                            for ref in risk.source_references:
                                st.caption(f"{ref.file_name} | {ref.source_location} | {ref.chunk_id}")
                                st.write(ref.evidence_excerpt)
                else:
                    st.info("No schedule risks detected in analyzed documents.")

                if risk_result.dependency_gaps:
                    st.markdown("**Dependency gaps**")
                    gap_rows = [
                        {
                            "Deliverable": gap.related_task_or_deliverable,
                            "Type": gap.gap_type,
                            "Owner": gap.responsible_person or "Unassigned",
                            "Impact": gap.potential_impact,
                        }
                        for gap in risk_result.dependency_gaps
                    ]
                    st.dataframe(pd.DataFrame(gap_rows), hide_index=True)

    with summary_cols[1]:
        with st.container(border=True):
            st.subheader("Blocker and action summary", anchor=False)
            if blocker_result is None:
                st.info("No blocker or action findings stored yet.")
            else:
                today_utc = datetime.now(timezone.utc).date()
                outstanding_actions = [
                    item
                    for item in blocker_result.assigned_action_items
                    if item.status != "Completed"
                ]
                unassigned_actions = [
                    item for item in outstanding_actions if item.assigned_person is None
                ]
                overdue_actions = []
                for item in outstanding_actions:
                    if item.due_date:
                        try:
                            if date.fromisoformat(item.due_date) < today_utc:
                                overdue_actions.append(item)
                        except ValueError:
                            pass

                with st.container(horizontal=True):
                    st.metric("Open blockers", value=len(blocker_result.unresolved_blockers), border=True)
                    st.metric("Pending decisions", value=len(blocker_result.pending_decisions), border=True)
                    st.metric("Outstanding actions", value=len(outstanding_actions), border=True)
                    st.metric("Overdue actions", value=len(overdue_actions), border=True)
                    st.metric("Unassigned actions", value=len(unassigned_actions), border=True)

                if blocker_result.unresolved_blockers:
                    st.markdown("**Pending blockers**")
                    blocker_rows = [
                        {
                            "Blocker": b.blocker_title,
                            "Category": b.category,
                            "Area": b.related_task_or_milestone,
                            "Owner": b.responsible_person or "Unassigned",
                            "Status": b.current_status,
                            "Source": b.source_document,
                        }
                        for b in blocker_result.unresolved_blockers
                    ]
                    st.dataframe(pd.DataFrame(blocker_rows), hide_index=True)

                if blocker_result.assigned_action_items:
                    st.markdown("**Action items**")
                    action_rows = [
                        {
                            "Action": item.action_description,
                            "Owner": item.assigned_person or "Unassigned",
                            "Due Date": item.due_date or "Unknown",
                            "Priority": item.priority,
                            "Status": item.status,
                            "Source": ", ".join(item.source_documents),
                        }
                        for item in blocker_result.assigned_action_items
                    ]
                    st.dataframe(pd.DataFrame(action_rows), hide_index=True)

                if blocker_result.pending_decisions:
                    st.markdown("**Pending decisions**")
                    for decision in blocker_result.pending_decisions:
                        st.caption(
                            f"- {decision.decision_description} ({decision.decision_status}) — Source: {decision.source_document}"
                        )

    with st.container(border=True):
        st.subheader("Generated documentation access", anchor=False)
        doc_records = [
            ("User Stories", milestone3_store.get_latest_generated_document("user_stories")),
            ("Risk Register", milestone3_store.get_latest_generated_document("risk_register")),
            ("Action Item List", milestone3_store.get_latest_generated_document("action_items")),
        ]
        doc_rows = [
            {
                "Document Type": label,
                "Status": record.status if record else "Not generated yet",
                "Last Generated (UTC)": record.generated_at if record else "-",
                "Sources": ", ".join(record.source_document_names) if record else "-",
            }
            for label, record in doc_records
        ]
        st.dataframe(pd.DataFrame(doc_rows), hide_index=True)
        st.caption(
            "Open the 'Documentation Generation' tab to view full narrative details and download Markdown, CSV, DOCX, or PDF exports."
        )
