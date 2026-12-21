from datetime import datetime, timezone
import uuid

import pandas as pd
import streamlit as st

from src.agent_dashboard import render_agents_section
from src.agent_store import AgentResultStore
from src.config import AppConfig, configure_logging, load_config
from src.dashboard.milestone3_dashboard import (
    render_conversational_assistant_section,
    render_documentation_generation_section,
    render_health_scoring_section,
    render_project_insights_dashboard,
)
from src.document_extractor import SUPPORTED_FILE_EXTENSIONS
from src.embedding_service import EmbeddingService
from src.exceptions import PipelineError
from src.health_scoring.health_calculator import (
    find_stale_agent_documents,
    refresh_project_health,
)
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.llm_client import LLMClient
from src.milestone3_models import IngestionAction, IngestionEventRecord
from src.milestone3_store import Milestone3Store
from src.models import IndexedDocumentSummary, IngestionResult, RetrievedChunk
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore

st.set_page_config(
    page_title="AI Project Intelligence & Risk Advisor",
    page_icon=":material/analytics:",
    layout="wide",
)


@st.cache_resource
def get_config() -> AppConfig:
    config = load_config()
    configure_logging(config)
    return config


@st.cache_resource
def get_embedding_service(model_name: str, cache_dir: str) -> EmbeddingService:
    from pathlib import Path

    return EmbeddingService(model_name=model_name, cache_dir=Path(cache_dir))


@st.cache_resource
def get_vector_store(vector_store_dir: str, collection_name: str) -> VectorStore:
    from pathlib import Path

    return VectorStore(
        vector_store_dir=Path(vector_store_dir),
        collection_name=collection_name,
    )


@st.cache_resource
def get_agent_store(agent_results_db_path: str) -> AgentResultStore:
    from pathlib import Path

    return AgentResultStore(database_path=Path(agent_results_db_path))


@st.cache_resource
def get_milestone3_store(agent_results_db_path: str) -> Milestone3Store:
    from pathlib import Path

    return Milestone3Store(database_path=Path(agent_results_db_path))


def get_llm_client(config: AppConfig) -> LLMClient:
    return LLMClient(config=config)


def build_services(
    config: AppConfig,
) -> tuple[
    DocumentIngestionPipeline,
    RetrievalService,
    VectorStore,
    AgentResultStore,
    Milestone3Store,
    LLMClient,
]:
    embedding_service = get_embedding_service(
        config.embedding_model_name,
        str(config.model_cache_dir),
    )
    vector_store = get_vector_store(
        str(config.vector_store_dir),
        config.collection_name,
    )
    agent_store = get_agent_store(str(config.agent_results_db_path))
    milestone3_store = get_milestone3_store(str(config.agent_results_db_path))
    llm_client = get_llm_client(config)
    ingestion_pipeline = DocumentIngestionPipeline(
        config=config,
        embedding_service=embedding_service,
        vector_store=vector_store,
    )
    retrieval_service = RetrievalService(
        config=config,
        embedding_service=embedding_service,
        vector_store=vector_store,
    )
    return (
        ingestion_pipeline,
        retrieval_service,
        vector_store,
        agent_store,
        milestone3_store,
        llm_client,
    )


def format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def render_sidebar(config: AppConfig) -> tuple[int, float]:
    with st.sidebar:
        st.header("Retrieval settings", anchor=False)
        top_k = st.slider(
            "Top-K results",
            min_value=1,
            max_value=15,
            value=min(config.default_top_k, 15),
            help="Maximum number of matching document chunks returned per query.",
        )
        similarity_threshold = st.slider(
            "Minimum cosine similarity",
            min_value=0.0,
            max_value=0.95,
            value=max(0.0, min(config.min_similarity_threshold, 0.95)),
            step=0.05,
            help="Chunks below this similarity score are filtered out as irrelevant.",
        )

        st.space("small")
        st.subheader("Pipeline configuration", anchor=False)
        st.caption(f"Embedding model: `{config.embedding_model_name}`")
        st.caption(f"LLM provider: `{config.llm_provider}` (`{config.llm_model}`)")
        st.caption(f"Chunk size: `{config.chunk_size}` chars")
        st.caption(f"Chunk overlap: `{config.chunk_overlap}` chars")
        st.caption(f"Max file size: `{config.max_file_size_mb}` MB")
        st.caption(
            f"Health weights: Scope {config.health_weight_scope:.0%} | "
            f"Timeline {config.health_weight_timeline:.0%} | "
            f"Blockers {config.health_weight_blockers:.0%}"
        )
        st.caption("Storage mode: Local ChromaDB + SQLite intelligence store")
        st.caption("Milestones 1–4: Incremental RAG, Agents, Docs, Health, Assistant & Dashboard")

    return top_k, similarity_threshold


def render_workflow_overview(
    indexed_documents: list[IndexedDocumentSummary],
    total_chunks: int,
    config: AppConfig,
    agent_store: AgentResultStore,
) -> None:
    st.title(config.app_name, anchor=False)
    st.caption(
        "Unified AI Project Intelligence & Risk Advisor: Ingest and incrementally update project documents, "
        "retrieve RAG evidence, run intelligence agents, generate docs, track project health, query the assistant, and monitor insights."
    )

    with st.container(border=True):
        st.markdown(
            ":blue-badge[1. Upload & Incremental Update] -> :blue-badge[2. Chunk & Embed] "
            "-> :green-badge[3. RAG Search] -> :violet-badge[4. Intelligence Agents] "
            "-> :orange-badge[5. Docs, Health, Assistant & Insights]"
        )

    with st.container(horizontal=True):
        st.metric(
            "Indexed documents",
            value=len(indexed_documents),
            border=True,
        )
        st.metric(
            "Stored vector chunks",
            value=total_chunks,
            border=True,
        )
        st.metric(
            "Supported formats",
            value="PDF, DOCX, CSV, TXT",
            border=True,
        )

    stale_map = find_stale_agent_documents(indexed_documents, agent_store)
    if indexed_documents and stale_map:
        new_files = sorted({name for names in stale_map.values() for name in names})
        st.caption(
            f"Incremental update status: {', '.join(new_files)} searchable via RAG & Assistant; refresh Project Intelligence Agents or Insights Dashboard to recompute structured scope, risks, blockers, and health."
        )


def render_ingestion_outcomes(outcomes: list[tuple[str, str, IngestionResult | None, str | None]]) -> None:
    for file_name, state, result, error_message in outcomes:
        if state == "success" and result is not None:
            if result.status == "skipped_duplicate":
                st.info(result.message, icon=":material/info:")
            else:
                st.success(result.message, icon=":material/check_circle:")
        elif state == "error" and error_message is not None:
            st.error(f"{file_name}: {error_message}", icon=":material/error:")


def _map_ingestion_action(result: IngestionResult) -> IngestionAction:
    if result.status == "skipped_duplicate":
        return "skipped_duplicate"
    if result.status == "reprocessed":
        return "reprocessed"
    if result.replaced_document_id is not None:
        return "replaced_version"
    if result.is_incremental:
        return "incremental_added"
    return "indexed"


def render_upload_section(
    ingestion_pipeline: DocumentIngestionPipeline,
    config: AppConfig,
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
) -> None:
    st.subheader("Upload and index project documents", anchor=False, icon=":material/upload_file:")
    st.caption(
        f"Supported formats: PDF, DOCX, CSV, TXT | Maximum file size: {config.max_file_size_mb} MB per file. "
        "Add new meeting notes or progress updates anytime without re-uploading prior files."
    )

    uploader_key = f"document_uploader_{st.session_state.uploader_revision}"
    uploaded_files = st.file_uploader(
        "Select one or more project documents",
        type=["pdf", "docx", "csv", "txt"],
        accept_multiple_files=True,
        key=uploader_key,
    )

    reprocess_existing = st.checkbox(
        "Reprocess if document is already indexed",
        value=False,
        help="When enabled, an already indexed document is safely re-indexed with fresh chunks and embeddings.",
    )
    replace_same_name = st.checkbox(
        "Replace prior indexed version when file name matches",
        value=False,
        help="Leave unchecked to preserve earlier files cleanly; enable only when replacing an older revision of the exact same filename.",
    )

    if uploaded_files:
        preview_rows = [
            {
                "File name": uploaded_file.name,
                "Size": format_file_size(uploaded_file.size),
            }
            for uploaded_file in uploaded_files
        ]
        st.dataframe(pd.DataFrame(preview_rows), hide_index=True)

    with st.container(horizontal=True):
        index_clicked = st.button(
            "Index uploaded documents",
            type="primary",
            icon=":material/bolt:",
            disabled=not uploaded_files,
        )
        clear_clicked = st.button(
            "Clear selection",
            icon=":material/close:",
            disabled=not uploaded_files,
        )

    if clear_clicked:
        st.session_state.uploader_revision += 1
        st.session_state.last_ingestion_outcomes = []
        st.rerun()

    if index_clicked and uploaded_files:
        outcomes: list[tuple[str, str, IngestionResult | None, str | None]] = []
        any_kb_change = False
        for uploaded_file in uploaded_files:
            now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
            with st.status(
                f"Processing '{uploaded_file.name}'...",
                expanded=True,
            ) as status_box:
                try:
                    uploaded_file.seek(0)
                    result = ingestion_pipeline.ingest_stream(
                        file_name=uploaded_file.name,
                        file_stream=uploaded_file,
                        declared_size_bytes=uploaded_file.size,
                        reprocess=reprocess_existing,
                        replace_same_filename=replace_same_name,
                        status_callback=lambda message, box=status_box: box.write(message),
                    )
                    if result.status == "skipped_duplicate":
                        status_box.update(
                            label=f"Skipped duplicate: {uploaded_file.name}",
                            state="complete",
                            expanded=False,
                        )
                    else:
                        any_kb_change = True
                        status_box.update(
                            label=f"Indexed: {uploaded_file.name} ({result.chunk_count} chunks)",
                            state="complete",
                            expanded=False,
                        )
                    milestone3_store.record_ingestion_event(
                        IngestionEventRecord(
                            event_id=f"evt_{uuid.uuid4().hex[:12]}",
                            document_id=result.document_id,
                            file_name=result.file_name,
                            file_type=result.file_type,
                            chunk_count=result.chunk_count,
                            action=_map_ingestion_action(result),
                            detail_message=result.message,
                            recorded_at=result.ingestion_timestamp or now_utc,
                        )
                    )
                    outcomes.append((uploaded_file.name, "success", result, None))
                except PipelineError as error:
                    status_box.update(
                        label=f"Failed: {uploaded_file.name}",
                        state="error",
                        expanded=True,
                    )
                    status_box.error(str(error))
                    milestone3_store.record_ingestion_event(
                        IngestionEventRecord(
                            event_id=f"evt_{uuid.uuid4().hex[:12]}",
                            document_id="none",
                            file_name=uploaded_file.name,
                            file_type=uploaded_file.name.rsplit(".", 1)[-1].upper() if "." in uploaded_file.name else "UNKNOWN",
                            chunk_count=0,
                            action="failed",
                            detail_message=str(error),
                            recorded_at=now_utc,
                        )
                    )
                    outcomes.append((uploaded_file.name, "error", None, str(error)))
                except Exception:
                    status_box.update(
                        label=f"Unexpected error: {uploaded_file.name}",
                        state="error",
                        expanded=True,
                    )
                    unexpected_message = (
                        "An unexpected error occurred while processing this file. "
                        "Check data/pipeline.log for technical details."
                    )
                    status_box.error(unexpected_message)
                    outcomes.append((uploaded_file.name, "error", None, unexpected_message))

        if any_kb_change:
            refresh_project_health(
                vector_store=vector_store,
                agent_store=agent_store,
                milestone3_store=milestone3_store,
                config=config,
            )

        st.session_state.last_ingestion_outcomes = outcomes
        st.session_state.last_management_notice = None
        st.session_state.last_search_response = None
        st.session_state.last_search_error = None
        st.rerun()

    if st.session_state.last_ingestion_outcomes:
        render_ingestion_outcomes(st.session_state.last_ingestion_outcomes)


def render_indexed_documents_section(
    ingestion_pipeline: DocumentIngestionPipeline,
    indexed_documents: list[IndexedDocumentSummary],
    config: AppConfig,
    vector_store: VectorStore,
    agent_store: AgentResultStore,
    milestone3_store: Milestone3Store,
) -> None:
    st.subheader("Indexed documents", anchor=False, icon=":material/database:")
    if not indexed_documents:
        st.info(
            "No documents have been indexed yet. Upload PDF, DOCX, CSV, or TXT files to build the local vector store.",
            icon=":material/info:",
        )
        return

    table_rows = [
        {
            "File name": document.file_name,
            "Type": document.file_type,
            "Chunks": document.chunk_count,
            "Size": format_file_size(document.file_size_bytes),
            "Uploaded (UTC)": document.uploaded_at,
            "Document ID": document.document_id,
        }
        for document in indexed_documents
    ]
    st.dataframe(pd.DataFrame(table_rows), hide_index=True)

    document_options = {
        f"{doc.file_name} ({doc.file_type}, {doc.chunk_count} chunks) [{doc.document_id}]": doc
        for doc in indexed_documents
    }
    selected_label = st.selectbox(
        "Manage an indexed document",
        options=list(document_options.keys()),
        key="manage_document_select",
    )
    selected_document = document_options[selected_label]

    with st.container(horizontal=True):
        reprocess_clicked = st.button(
            "Reprocess selected document",
            icon=":material/refresh:",
            disabled=not selected_document.has_saved_file,
        )
        delete_clicked = st.button(
            "Remove from vector store",
            icon=":material/delete:",
        )

    if reprocess_clicked:
        try:
            with st.status(
                f"Reprocessing '{selected_document.file_name}'...",
                expanded=True,
            ) as status_box:
                result = ingestion_pipeline.reprocess_document(
                    document_id=selected_document.document_id,
                    status_callback=lambda message, box=status_box: box.write(message),
                )
                status_box.update(
                    label=f"Reprocessed '{selected_document.file_name}'",
                    state="complete",
                    expanded=False,
                )
            milestone3_store.record_ingestion_event(
                IngestionEventRecord(
                    event_id=f"evt_{uuid.uuid4().hex[:12]}",
                    document_id=result.document_id,
                    file_name=result.file_name,
                    file_type=result.file_type,
                    chunk_count=result.chunk_count,
                    action="reprocessed",
                    detail_message=result.message,
                    recorded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
            )
            refresh_project_health(vector_store, agent_store, milestone3_store, config)
            st.session_state.last_management_notice = ("success", result.message)
            st.session_state.last_search_response = None
            st.session_state.last_search_error = None
            st.rerun()
        except PipelineError as error:
            st.error(str(error), icon=":material/error:")

    if delete_clicked:
        try:
            deleted_count = ingestion_pipeline.delete_document(selected_document.document_id)
            delete_msg = f"Removed '{selected_document.file_name}' ({deleted_count} chunk(s)) from the vector database."
            milestone3_store.record_ingestion_event(
                IngestionEventRecord(
                    event_id=f"evt_{uuid.uuid4().hex[:12]}",
                    document_id=selected_document.document_id,
                    file_name=selected_document.file_name,
                    file_type=selected_document.file_type,
                    chunk_count=deleted_count,
                    action="deleted",
                    detail_message=delete_msg,
                    recorded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
            )
            refresh_project_health(vector_store, agent_store, milestone3_store, config)
            st.session_state.last_management_notice = (
                "success",
                delete_msg,
            )
            st.session_state.last_search_response = None
            st.session_state.last_search_error = None
            st.rerun()
        except PipelineError as error:
            st.error(str(error), icon=":material/error:")

    if st.session_state.last_management_notice:
        notice_kind, notice_text = st.session_state.last_management_notice
        if notice_kind == "success":
            st.success(notice_text, icon=":material/check_circle:")

    events = milestone3_store.list_ingestion_events(limit=15)
    if events:
        with st.expander(f"Incremental upload and update log ({len(events)})", icon=":material/history:"):
            event_rows = [
                {
                    "Time (UTC)": evt.recorded_at,
                    "File": evt.file_name,
                    "Type": evt.file_type,
                    "Action": evt.action,
                    "Chunks": evt.chunk_count,
                    "Details": evt.detail_message,
                }
                for evt in events
            ]
            st.dataframe(pd.DataFrame(event_rows), hide_index=True)


def render_retrieved_chunk_card(rank: int, chunk: RetrievedChunk) -> None:
    with st.container(border=True):
        header_cols = st.columns([3, 1], vertical_alignment="center")
        with header_cols[0]:
            st.markdown(f"**#{rank} — {chunk.file_name}**")
            location_parts = [chunk.file_type, chunk.source_location]
            if chunk.page_number is not None and f"Page {chunk.page_number}" not in chunk.source_location:
                location_parts.append(f"Page {chunk.page_number}")
            location_parts.append(f"Chunk {chunk.chunk_index + 1} of {chunk.total_chunks}")
            st.caption(" | ".join(location_parts))
        with header_cols[1]:
            st.metric(
                "Cosine similarity",
                value=f"{chunk.similarity_score:.3f}",
                help="Computed from ChromaDB cosine distance (1 - distance). Higher indicates closer semantic match.",
            )

        st.caption(
            f"Cosine distance (lower is closer): `{chunk.cosine_distance:.4f}` | "
            f"Chunk ID: `{chunk.chunk_id}`"
        )
        st.write(chunk.text)


def render_search_section(
    retrieval_service: RetrievalService,
    indexed_documents: list[IndexedDocumentSummary],
    top_k: int,
    similarity_threshold: float,
) -> None:
    st.subheader("Search indexed project documents", anchor=False, icon=":material/search:")
    st.caption(
        "Enter a question or topic. Your query is embedded with the same model and compared against stored chunks using cosine similarity."
    )

    filter_options: dict[str, str | None] = {"All indexed documents": None}
    for document in indexed_documents:
        label = f"{document.file_name} ({document.file_type}) [{document.document_id}]"
        filter_options[label] = document.document_id

    with st.form("search_form"):
        search_query = st.text_input(
            "Search query",
            placeholder="e.g., What are the timeline delays, budget risks, or compliance gaps?",
        )
        selected_scope_label = st.selectbox(
            "Filter search scope",
            options=list(filter_options.keys()),
        )
        search_submitted = st.form_submit_button(
            "Search documents",
            type="primary",
            icon=":material/search:",
        )

    if search_submitted:
        selected_document_id = filter_options[selected_scope_label]
        try:
            response = retrieval_service.search(
                search_query=search_query,
                top_k=top_k,
                min_similarity_threshold=similarity_threshold,
                document_id=selected_document_id,
            )
            st.session_state.last_search_response = response
            st.session_state.last_search_error = None
        except PipelineError as error:
            st.session_state.last_search_response = None
            st.session_state.last_search_error = str(error)

    if st.session_state.last_search_error:
        st.error(st.session_state.last_search_error, icon=":material/error:")
        return

    response = st.session_state.last_search_response
    if response is None:
        return

    if not response.retrieved_chunks:
        st.warning(response.message, icon=":material/search_off:")
        return

    st.success(
        f"{response.message} (Checked top {response.total_candidates_checked} candidate(s) above similarity threshold {similarity_threshold:.2f}.)",
        icon=":material/check_circle:",
    )
    for rank, chunk in enumerate(response.retrieved_chunks, start=1):
        render_retrieved_chunk_card(rank, chunk)


st.session_state.setdefault("uploader_revision", 0)
st.session_state.setdefault("last_ingestion_outcomes", [])
st.session_state.setdefault("last_management_notice", None)
st.session_state.setdefault("last_search_response", None)
st.session_state.setdefault("last_search_error", None)

try:
    app_config = get_config()
    (
        ingestion_pipeline,
        retrieval_service,
        vector_store,
        agent_store,
        milestone3_store,
        llm_client,
    ) = build_services(app_config)
except PipelineError as startup_error:
    st.error(f"Application initialization failed: {startup_error}", icon=":material/error:")
    st.stop()

top_k, similarity_threshold = render_sidebar(app_config)

try:
    indexed_documents = ingestion_pipeline.list_indexed_documents()
    total_chunks = vector_store.get_total_chunk_count()
except PipelineError as load_error:
    st.error(str(load_error), icon=":material/error:")
    st.stop()

render_workflow_overview(indexed_documents, total_chunks, app_config, agent_store)

(
    knowledge_tab,
    agents_tab,
    docs_tab,
    health_tab,
    assistant_tab,
    dashboard_tab,
) = st.tabs(
    [
        "Document Upload & Knowledge Base",
        "Project Intelligence Agents",
        "Documentation Generation",
        "Project Health",
        "Conversational Assistant",
        "Project Insights Dashboard",
    ]
)

with knowledge_tab:
    upload_col, search_col = st.columns([1, 1.2], gap="large")

    with upload_col:
        with st.container(border=True):
            render_upload_section(
                ingestion_pipeline,
                app_config,
                vector_store,
                agent_store,
                milestone3_store,
            )
        with st.container(border=True):
            render_indexed_documents_section(
                ingestion_pipeline,
                indexed_documents,
                app_config,
                vector_store,
                agent_store,
                milestone3_store,
            )

    with search_col:
        with st.container(border=True):
            render_search_section(
                retrieval_service,
                indexed_documents,
                top_k,
                similarity_threshold,
            )

with agents_tab:
    render_agents_section(
        config=app_config,
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        indexed_documents=indexed_documents,
    )

with docs_tab:
    render_documentation_generation_section(
        config=app_config,
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        milestone3_store=milestone3_store,
        indexed_documents=indexed_documents,
    )

with health_tab:
    render_health_scoring_section(
        config=app_config,
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=milestone3_store,
    )

with assistant_tab:
    render_conversational_assistant_section(
        config=app_config,
        retrieval_service=retrieval_service,
        llm_client=llm_client,
        agent_store=agent_store,
        milestone3_store=milestone3_store,
        indexed_documents=indexed_documents,
    )

with dashboard_tab:
    render_project_insights_dashboard(
        config=app_config,
        vector_store=vector_store,
        agent_store=agent_store,
        milestone3_store=milestone3_store,
        indexed_documents=indexed_documents,
        retrieval_service=retrieval_service,
        llm_client=llm_client,
    )
